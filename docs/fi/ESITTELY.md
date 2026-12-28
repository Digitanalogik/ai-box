# AI Box: näkymätön hiekkalaatikko koodausagenteille

AI Box ajaa koodausagentteja kertakäyttöisissä virtuaalikoneissa paikallista kielimallia vasten. Se mittaa, mitä agentti kuluttaa, ja tarkistaa, mitä se muuttaa. Agentti näkee tavallisen Linux-työaseman: komentotulkin, työhakemiston ja kielimallin. Oikeita avaimia tai verkkoyhteyttä se ei saa.

**Projekti on prototyyppi.** Tehtävät ovat keksittyjä, salaisuudet testiavaimia ja mallit omalla työasemalla. Tuotantokäyttöä tai automaattista julkaisua ei ole hyväksytty.

**AI Box on toistaiseksi vain paikalliseen käyttöön.** Se on eristysympäristö ja tutkimusalusta. Siihen ei liitetä pilvialustoja, eikä agentteja ajeta laatikon ulkopuolella valmistajan kirjautumisella ja mallilla. Näin AI Box pysyy yksinkertaisena. Asia arvioidaan uudestaan, jos olosuhteet tai tavoitteet muuttuvat ([ADR-0016](../adr/0016-local-only.md), [pilvimallien tutkimus](../results/cloud-models-study-2026-12-28.md)).

Tulokset kuvina: [git.viest.in](https://git.viest.in/) · [LB3-muistio (PDF)](LB3-AI-Factory.pdf) · [LB3 / Carbon (PDF)](AI_Box_LB3_–_Data-Driven_Decisions_by_Gemini_4_Carbon.pdf) · [LB3-tarkistus (PDF)](AI-BOX-LB3-Carbon-Audit.pdf) · [Kaaviot](KAAVIOT.md) · [Benchmark](HARNESS-BENCHMARK.md) · [Tietoturva](TIETOTURVA-YHTEENVETO.md) · [Ajo-ohjeet](QUICKSTART-LIVE.md)

## 1. Mitä yhdelle tehtävälle tapahtuu?

1. **Eristys tarkistetaan ensin.** Agentti toimii gVisor-kontissa, ja kontti toimii kertakäyttöisessä Incus KVM -virtuaalikoneessa, jossa ei ole verkkokorttia. Tehtävä on kirjoitussuojattuna hakemistossa `/input`, ja agentti muokkaa hakemistoa `/workspace`. Orkestroija tarkistaa kontin ulkopuolelta käyttäjän, oikeudet, liitokset ja reitit. Vasta sitten agentti saa avaimen, joka kelpaa vain tähän ajoon.
2. **Yhdyskäytävä rajaa mallikutsut.** Agentti käyttää yhtä neljästä rajapinnasta: Chat Completions, Responses, Messages tai sillattu Gemini. Yhdyskäytävä kokoaa jokaisen pyynnön uudelleen tunnetuista kentistä, estää tunnistamansa salaisuudet ja varaa tokenbudjetin.
3. **Valvonta tarkistetaan ennen jokaista kutsua.** gVisorin anturi (`seccheck`) seuraa valittuja järjestelmäkutsuja. Jos kerääjä ei kuittaa olevansa valmis, kutsu pysähtyy virheeseen `503 monitoring_unavailable`. Anturi raportoi viiveellä, joten päästetty kutsu ei vielä todista, ettei mitään ollut ehtinyt tapahtua.
4. **Vientiportti tarkastaa muutokset.** Kirjoittajat pysäytetään ennen tarkastusta. Pakkaaja hylkää linkit ja erikoistiedostot, ja muutostarkastus nostaa esiin riskit, kuten Git-koukut, CI-tiedostot ja agenttien asetukset. Mitään ei viedä ulos ilman ihmisen hyväksyntää juuri tälle tulokselle.
5. **Todentaja ajaa testit toisessa kontissa,** jossa ei ole verkkoa. Agentin oma ilmoitus onnistumisesta ei kelpaa. Benchmark-tehtävien tuomio annetaan kontin ulkopuolella, eivätkä odotetut arvot käy kontissa.
6. **Pistekortti kokoaa tuloksen:** testit, kulutuksen, hälytykset ja sen, kuinka pitkälle tulokseen voi luottaa. `READY_FOR_REVIEW` tarkoittaa, että tulos odottaa ihmisen tarkastusta.

## 2. Mitä on mitattu?

| Sarja | Mitä ajettiin | Tulos |
|---|---|---|
| **Ensimmäiset Pi-ajot**, 16.–18.12.2026 | Pi, ensin virtuaalikoneen omalla Qwen3-mallilla ja sitten työaseman Qwen4-mallilla | Agentti ratkaisi tehtäviä paikallisella mallilla eristetyssä koneessa ([Qwen3](../results/pi-study-2026-12-16.md), [Qwen4](../results/p21-study.md), [valvottu kierros](../results/live-round-2026-12-18.md)). |
| **[LB1](https://git.viest.in/lb1/)**, 20.12.2026 | 8 agenttia, 5 pientä tehtävää, 720 ajoa | Kaikki läpi. Erot olivat ajassa, tokeneissa ja muistissa. |
| **Kolme uutta rajapintaa**, 21.–23.12.2026 | [Codex CLI](../results/codex-responses-2026-12-21.md) 45, [Claude Code](../results/claude-code-study-2026-12-22.md) 180 ja [Antigravity](../results/antigravity-study-2026-12-22.md) 60 ajoa | Kaikki läpi |
| **[LB2](https://git.viest.in/lb2/)**, 24.12.2026 | 11 agenttia, Claude Code kahdessa tilassa. 10 tehtävää, joista 5 vaikeaa. 396 ajoa. | Agentit ratkaisivat 24–30 tehtävää 30:stä, ja ero voi olla sattumaa. Aika ja energia eroavat 2,4-kertaisesti, syötetokenit 3,5-kertaisesti ja muisti 5,5-kertaisesti ([tutkimus](../results/lb2-study-2026-12-24.md)). |
| **[LB3](https://git.viest.in/lb3/)**, 28.12.2026 | Yksi agentti (Pi) ja 7 paikallista mallia päättelytasoineen: 22 asetusta, 660 ajoa | 591/660 ratkaistu (89,55 %), 580/660 puhtaita, 19 h 51 min agenttiaikaa ja 5,649 kWh GPU-energiaa. Erot ajassa ja energiassa olivat selviä; yksikään 28 ennalta valitusta vertailusta ei täyttänyt erokriteeriä ([tutkimus](../results/lb3-study-2026-12-28.md), [päätösmuistio](LB3-AI-Factory.pdf), [Carbon-esitys](AI_Box_LB3_–_Data-Driven_Decisions_by_Gemini_4_Carbon.pdf), [Carbon-tarkistus](AI-BOX-LB3-Carbon-Audit.pdf)). |

LB2:ssa Pi oli nopein ja ratkaisi 28 tehtävää. Codex CLI tarvitsi vähiten muistia. Claude Code ratkaisi `--bare`-tilassa kaikki 30, mutta käytti kaksi kertaa Pi:n ajan. LB3:ssa vain Mistral 5 Nano ratkaisi `max`-tasolla kaikki 30 puhtaasti, ja siihen kului 119,5 minuuttia. Muse Glimmer 1.5 ratkaisi `medium`-tasolla 29 tehtävää 30:stä puhtaasti 24,5 minuutissa. Ajat ovat agenttiaikaa. PDF-raporteissa samat ajot ovat noin 50 sekuntia pidempiä, koska niissä ovat mukana myös kontin valmistelu ja tuloksen tarkistus. Lisää tuloksista on [benchmark-sivulla](HARNESS-BENCHMARK.md#7-mitä-lb2-ja-lb3-kertoivat) sekä kolmessa LB3-raportissa ([päätösmuistio](LB3-AI-Factory.pdf), [Carbon-esitys](AI_Box_LB3_–_Data-Driven_Decisions_by_Gemini_4_Carbon.pdf) ja [Carbon-tarkistus](AI-BOX-LB3-Carbon-Audit.pdf)).

## 3. Mikä on kesken?

- **Salaisuushaussa on aukkoja.** [Auditointi 27.12.2026](AUDITOINTI-2026-12-27.md) löysi neljä tapaa, joilla kahteen osaan jaettu salaisuus pääsee yhdyskäytävän ohi. LB3 ajettiin samalla yhdyskäytävällä, joka auditoitiin, ja aukot korjataan seuraavaksi (M3.8).
- **Taidon mittaaminen on vielä karkeaa.** Kymmenen tehtävää paljastaa vain suuret erot. Agenttien vertailuun tarvitaan noin 40 vaikeaa tehtävää ja tiukempi sääntö selvälle erolle (M3.37).
- **Mallipalvelin kuuntelee kaikkia verkkoliitäntöjä.** Pääsyä lähiverkosta ei ole testattu (C9).
- **Mitään ei ole vapautettu.** Jokaisessa tuloksessa on `runtime_verified=false` ja `release_gate_opened=false`. Kubernetes-osa (Stage 2) on jäädytetty, kunnes sille on oikea klusteri tai sponsori (M4.3).

Kaikki avoimet työt ovat [työjonossa](../ROADMAP.md#open-work).

## 4. Miten agentti käyttää työaseman mallia?

Virtuaalikoneessa ei ole verkkokorttia, joten pyynnöt kulkevat `incus exec -T` -istunnon läpi. Yhdyskäytävä antaa hyväksymänsä pyynnön Unix-pistokkeen kautta välittäjälle, ja pyyntö kulkee istunnon tulostevirrassa työasemalle. Työaseman välittäjä tarkistaa sen uudestaan, lisää oikean API-avaimen ja kutsuu vain osoitetta `http://127.0.0.1:8000`. Vastaus palaa istunnon syötevirrassa, ja yhteys päättyy istuntoon.

Kehotteet ja niiden sisältämä lähdekoodi kulkevat siis virtuaalikoneesta työasemalle, ja salaisuushaku tunnistaa vain tuntemansa muodot. **Käytä vain vaaratonta testiaineistoa.** [Tekninen kuvaus](../architecture.md#host-inference-for-an-offline-pi-run) · [kaavio](KAAVIOT.md) · [ohje](QUICKSTART-LIVE.md#6-pi-ja-työaseman-qwen4)
