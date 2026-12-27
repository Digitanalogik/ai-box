# AI-johtamisen pelikirja ja Case Study: 1 ihminen + 4 erikoistunutta AI-kehittäjää

Tämä dokumentti kuvaa *AI Agent Sandbox ("The Invisible Box")* -projektissa rakennetun ja käytännössä koetellun johtamismallin, jossa **yksi ihminen (AI Lead / Pääarkkitehti)** ohjaa **neljää eri kielimallia** rinnakkaisena ohjelmistotiiminä — sekä rehelliset opit siitä, miten AI-tiimin yli-insinööröinti pysäytetään.

---

## 1. Miksi neljä eri mallia yhden yleismallin sijaan?

Neljän huippumallin käyttäminen samanlaisina yleiskoodareina tuhlaa sekä krediittejä että mallien erityisvahvuuksia. Lisäksi saman mallin pyytäminen tarkastamaan omaa koodiaan jättää mallikohtaiset sokeat pisteet voimaan.

Projektissa roolit jaettiin todennetun vahvuuden mukaan:

| Rooli | Tekijä & Työkalu | Vastuualue | Kovin suojakaide |
|---|---|---|---|
| **AI Lead & Julkaisuvalta** | **Tatu (Ihminen)** (`master`) | Arkkitehtuuripäätökset, viipaleiden jako, diffien tarkastus, `--no-ff`-yhdistämiset ja riitojen ratkaisu | Ei koskaan delegoi `master`-haaran merge-oikeutta tai tuotantopäätöstä sokkona agentille |
| **Pääarkkitehti & Integraattori** | **Gemini 4 Neon** (Antigravity) | Järjestelmäintegraatio, ydinmoduulit, dokumentaatio, arkkitehtuurikaaviot ja kokonaiskuva | Kaikki tietoturvakriittinen koodi menee silti toisen mallin hyökkäävään katselmukseen |
| **Järjestelmä- ja turvatoteuttaja** | **Claude Opus 5.6** (Claude Code) | Vaativat ydinrakenteet (yhdyskäytävä, `/proc`-attestaatio, `runsc`-kokeet) | Säästetään kovan vivun ydinkoodiin — ei tuhlata rutiinitesteihin tai toistokierroksiin |
| **Hyökkäävä tietoturvatarkastaja** | **ChatGPT 6.3 Astra** (OpenAI Codex) | Armoton PR-tietoturvakatselmointi, raja-arvo-/kilpailutilannehyökkäykset ja JSON-sopimukset | Sidottu *Anti-Yak-Shaving*-sääntöön: max 2 kierrosta, pakollinen `<= 150 LOC` toistokoodi |
| **Rajattujen moduulien toteuttaja** | **Qwen4-35B-A3B** (VSCode / Cline) | Selkeästi speksatut kokonaisuudet (Export Gate, CLI, benchmark-kalusteet, yksikkötestit) | Aina tarkka tehtäväkortti, rajatut kirjoituspolut ja pakollinen vertaiskatselmointi |

---

## 2. Tekninen toimintamalli: Nolla kopioi-liitä-kaaosta

### 2.1 Yksi automaattisesti latautuva sääntöperusta
Pitkiä ohjekehotteita ei kopioida käsin istunnosta toiseen. Jokainen työkalu lataa samat projektisäännöt ja 10 turvainvarianttia (`I1–I10`) automaattisesti:
- `AGENTS.md` — kanoninen perustuslaki (Codex ja Antigravity lukevat suoraan).
- `CLAUDE.md` ja `.clinerules/01-project.md` — ohuet osoittimet `AGENTS.md`-tiedostoon.
- `.agents/skills/` — vakioidut taidot luovutukselle (`slice-handoff`), ristiinkatselmoinnille (`ai-box-review`), integroinnille (`slice-integrate`) ja dokumenttien päivitykselle (`docs-update`).

Omistaja käynnistää kaksi viimeistä yhdellä sanalla. **`GO!`** yhdistää katselmoidun viipaleen `master`-haaraan, ja **`DOC!`** saattaa README:n, työjonon ja suomenkieliset oppaat ajan tasalle.

### 2.2 Rinnakkaiset Git-worktreet ja tiukka tiedosto-omistus
Ennen rinnakkaista toteutusta yhteiset tietosopimukset (`contracts/*.schema.json`) jäädytetään `master`-haarassa. Sen jälkeen jokainen tehtäväviipale saa oman sisarhakemistonsa (`tools/wt.py create <viipale>`) ja **omat eksklusiiviset kirjoituspolkunsa**:
- Erilliset työpuut ja sovitut tiedostorajat vähentävät päällekkäisiä muutoksia.
- **Pakollinen ristiinkatselmointi (`Author != Reviewer`):** Eri malli tarkastaa valmiin haaran hyökkääjän näkökulmasta. Tämä löysi oikeita kriittisiä vikoja (esim. Codex löysi negatiivisen `max_tokens`-budjettiohituksen ja Gemini SSE-suoratoiston *Evidence Barrier* -ohituksen). Viimeksi Gemini 4 Carbon löysi Clauden kirjoittamasta yhdyskäytävästä [neljä tapaa](AUDITOINTI-2026-12-27.md) ohittaa salaisuushaku.

---

## 3. Rehellinen retrospektiivi: Mihin AI-tiimi kompastuu ilman ihmisen jarrua?

Kun neljä nopeaa kielimallia tuottaa koodia ja testejä rinnakkain, suurin riski **ei ole syntaksivirhe, vaan hallitsematon yli-insinööröinti**:

1. **Ilmiö 1 — ”Tier-1-perfektionismin dopamiinisilmukka”:**
   Auditointivaiheessa `make check` löysi 548 testiä, joista kahdeksan ohitettiin. Mallit optimoivat sitä, mitä ne pystyivät mittaamaan ilman virtuaalikonetta tai klusteria. Syntyi yli 27 000 riviä huolellisesti tyyppitarkistettua Pythonia ja Kubernetes-manifesteja ennen kuin yhtäkään oikeaa koodausagenttia oli ajettu virtuaalikoneessa.
2. **Ilmiö 2 — Jaettu sokea piste ja kehäpäätelmätestit:**
   Kun neljä kielimallia lukee samaa repoa, ne omaksuvat samat oletukset. Kaksi täysin kylmää ulkoista auditointia (*Claude Fable 5.2* ja *Gemini 4 Carbon*) paljasti saumoja, joita yksikään sisäinen kierros ei nähnyt:
   - Kaikki mallit olettivat Rootless Dockerin toimivan, vaikka Linuxin nimiavaruudet estävät sen kolmessa kohdassa (`CBN-01` / `FBL-03`).
   - Tuottajan ja kuluttajan välissä testit tarkistivat abstraktia skeemaa oikean koodin sijaan (esim. OTel-konfiguraatio pudotti 10/15 yhdyskäytävän lokikenttää vihreistä testeistä huolimatta).
   - Yli 2 000 rivin PR-viipaleet ylittivät yhden ihmisen kyvyn lukea jokainen rivi illassa.

---

## 4. Ratkaisu: ”Reality Reset” ja 7 pysyvää suojakaidetta AI-tiimille

Kylmien auditointien perusteella projektin sääntöihin (`AGENTS.md` §4) asennettiin kovat jarrut, jotka muuttivat tekemisen välittömästi takaisin ketteräksi:

1. **Muutoksen koko perustellaan.** Yli 500 tuotekoodirivin nettolisäys vaatii lyhyen perustelun katselmointia varten. Omistaja hyväksyi P2.1:n 529 rivin nettolisäyksen, joka mahdollisti saman Pi-ajon mittaamisen anturilta työaseman mallipalveluun asti.
2. **Stage 2 pysyy jäädytettynä.** Kymmenen peräkkäistä aitoa VM-ajoa on jo saatu, mutta todellinen kohdeklusteri tai sponsori puuttuu.
3. **Ei yhdistämistä ilman mockaamatonta todistetta (*No Unmocked Proof, No Merge*):** Pelkkä vihreä yksikkötesti mockeilla ei riitä — jokaisessa katselmuksessa on ajettava oikeiden moduulien välinen savutesti tai live-konttikomento ja liitettävä tuloste mukaan.
4. **Kahden agentin oletussilmukka (1 Rakentaja + 1 Hyökkääjä):** Neljän mallin samanaikainen hajautus säästetään vain isoihin virstanpylväisiin; arjessa kaksi mallia minimoi ihmisen kontekstinvaihtokuorman.
5. **Korkeintaan kaksi katselmointikierrosta, sitten omistajan päätös:** Estää agentteja kirjoittamasta 500 riviä ”miellyttämiskoodia” teoreettisten reunatapausten vuoksi.
6. **Suhteellisuussuodatin tietoturvalöydöksille:** `CRITICAL`/`HIGH`-luokitus sallitaan vain hyökkäyspoluille, jotka vaarantavat isäntäkoneen/kotiverkon, vuotavat salaisuuksia, salakuljettavat tiedostoja vientiportin ohi tai väärentävät todentamistilan.
7. **Yksi aktiivinen työjono (`ROADMAP.md`):** Lopetettiin kahden tai kolmen päällekkäisen seurantalistan päivittäminen jokaisen yhdistämisen yhteydessä.

---

## 5. Mitä tästä mallista voi monistaa yrityskäyttöön?

- **Deterministiset rajat (Git-worktreet + lukitut JSON-sopimukset + rajatut polut)** skaalautuvat suoraan yrityksen AI-avusteiseen ohjelmistokehitykseen.
- **Eri malliperheiden ristiinkatselmointi** leikkaa yksittäisen mallin hallusinaatiot murto-osaan — mutta **vain silloin, kun katselmointi pakotetaan ajamaan oikeaa suoritusympäristöä vasten**.
- **Ihmisen tärkein tehtävä AI-tiimin vetäjänä on rajaus:** kielimallit rakentavat mielellään pankkitason klusteriarkkitehtuuria tyhjän päälle, ellei ihminen pidä maalia lukittuna seuraavaan mitattavaan live-suoritukseen.
