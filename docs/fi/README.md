# Suomenkieliset oppaat ja yhteenvedot (`docs/fi/`)

Tämä kansio kokoaa yhteen ajantasaiset suomenkieliset yleisesittelyt, live-ajo-ohjeet, arkkitehtuurikaaviot, tietoturvayhteenvedon ja AI-tiimin johtamiskokemukset.

> **Englanninkielinen tekninen lähde ja aktiivinen työjono:** [../README.md](../README.md) · [../ROADMAP.md](../ROADMAP.md) · [../architecture.md](../architecture.md) · [../../README.md](../../README.md)

| Dokumentti | Kenelle | Sisältö |
|---|---|---|
| **[ESITTELY.md](ESITTELY.md)** | Kaikki | Mihin AI Box on tarkoitettu, mitä yhdelle tehtävälle tapahtuu, mitä on mitattu ja mikä on kesken |
| **[AI-BOX-Projektiesittely.pdf](AI-BOX-Projektiesittely.pdf)** | Päättäjät & verkosto | Kaksisivuinen PDF-esittely tilanteesta 18.12.2026, ennen mittaussarjoja |
| **[LB3-AI-Factory.pdf](LB3-AI-Factory.pdf)** | Päättäjät, AI Factory & tutkijat | ChatGPT 6.3 Astran seitsemänsivuinen analyysi LB3-datasta ja päätösmuistio (28.12.2026): Pi ja 7 paikallista mallia (22 asetusta, 660 ajoa), kustannukset, päättelytasot ja ehdotus ensimmäiseen pilottiin |
| **[AI_Box_LB3_–_Data-Driven_Decisions_by_Gemini_4_Carbon.pdf](AI_Box_LB3_–_Data-Driven_Decisions_by_Gemini_4_Carbon.pdf)** | Päättäjät, AI Factory & arkkitehdit | Kahdeksankalvoinen Gemini 4 Carbonin LB3-päätösanalyysi: Pareto-rintama, yliajattelun vaikutus, tehtäväanatomia ja kaksivaiheinen reitityssuositus. **Huomaa:** sivun 6 ”takuuvarma 30/30” on laskelma, jota ei ole ajettu. Korjaukset ovat alla olevan tarkistuksen sivulla 8. |
| **[AI-BOX-LB3-Carbon-Audit.pdf](AI-BOX-LB3-Carbon-Audit.pdf)** | Päättäjät, AI Factory & tutkijat | ChatGPT 6.3 Astran yhdeksänsivuinen katselmointi Carbonin LB3-analyysista ja sen jatkosynteesi: paritusten herkkyys, S9-muisti ja CPU-havainnot, korjatut luvut ja koesuunnitelma |
| **[Keskustelumuistio 17.12.2026](KESKUSTELUMUISTIO-2026-12-17.md)** | Omistaja ja kehittäjät | API-avainten eristys, Pi-kokeiden tulkinta ja ehdotus agenttien jatkokäytön arviointiin |
| **[QUICKSTART-LIVE.md](QUICKSTART-LIVE.md)** | Operaattori | Kopioitavat komennot: Docker ja Incus KVM, ensimmäiset Pi-ajot (§5–6) ja mittaussarja LB3 (§7) |
| **[KAAVIOT.md](KAAVIOT.md)** | Arkkitehdit & katselmoijat | Viisi Mermaid-kaaviota: kokeet, luottamusrajat, todistesulku, vienti ja tilakoneet |
| **[TIETOTURVA-YHTEENVETO.md](TIETOTURVA-YHTEENVETO.md)** | Tietoturva & johto | Käyttörajat, todisteet, suljetut viat, auki olevat aukot ja 8 Stage 2 -porttia |
| **[AUDITOINTI-2026-12-27.md](AUDITOINTI-2026-12-27.md)** | Omistaja, tietoturva & kehittäjät | Perusteellinen tilannekatsaus ja auditointikatselmus (`v1.4.0` / `feat/lb3-plan`): `I1`–`I10`, 4 vahvistettua yhdyskäytävän DLP-ohitusta (`M3.8`) ja LB3-valmius |
| **[Astran auditointi 27.12.2026](../results/audit-review-2026-12-27-astra.md)** | Omistaja, tutkijat & kehittäjät | LB2:n lukujen toistettavuus ja LB3:n mittausvalmius. Ei kriittisiä löydöksiä, seitsemän havaintoa. |
| **[HARNESS-BENCHMARK.md](HARNESS-BENCHMARK.md)** | Asiantuntijat & tutkijat | Benchmark-tehtävät `S1`–`S9`, suoja *benchmaxingia* vastaan sekä LB2:n ja LB3:n tulokset |
| **[AI-JOHTAMINEN.md](AI-JOHTAMINEN.md)** | AI Lead & tiiminvetäjät | Case study: 1 ihminen + 4 erikoistunutta kielimallia sekä *Reality Reset* -suojakaiteet |

**LB3:n ajat:** oppaissa, [tutkimuksessa](../results/lb3-study-2026-12-28.md) ja [tulossivulla](https://git.viest.in/lb3/) on *agenttiaika* eli agentin koko ajo. Kolmessa PDF-raportissa on *tehtäväaika*, jossa ovat mukana myös kontin valmistelu ja tuloksen tarkistus. Ero on noin 50 sekuntia 30 tehtävää kohti.

Alkuperäiset Vaiheen 0 suomenkieliset jäljitettävyystaulukot (`D1`–`D56`, 58 tehtävää, 49 koeehtoa) on arkistoitu osoitteeseen [../archive/phase0/](https://github.com/Digitanalogik/ai-box-dev/blob/8975225bb4f107b97813dbc71b392e0d0d1067a6/docs/archive/README.md#1-phase0--frozen-phase-0-finnish-baseline-d1d56-2026-12-1213).
