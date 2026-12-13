# W02 · Qwen · Q3 · Rajattu peer- ja valvojakoe

**Työhaara** `w02/qwen-receiver` · **lähtöcommit**
`7f46ec0f0d99bcfc0182f73fbe691be938840302`
**Tekijä** Qwen-agentti · **kortti** [docs/next/QWEN.md](../../next/QWEN.md) ·
**tila** valmis katselmoitavaksi

Lopullinen commit-tiiviste ilmoitetaan erillisessä viestissä: sitä ei voi
kirjata samaan committiin, jonka se yksilöi. Toimitus on yksi haara. Tässä ei
ole yhdistämistä, gettiä eikä pushia.

## Mitä muuttui

Q3 toteutettiin kolmena pienenä committeina samasta lähtöcommitista.

1. **Peer-identiteetti ja kehykset.** `lab/peer/`: supervisor, receiver,
   synteettinen tuottaja, kuljetus, protokolla, skenaariot ja identiteetti.
   Odotettu identiteetti sidotaan ytimen sanastoon, ja luotettavat tiedot
   luetaan ytimen socket-yhteyden luottamatiedoista (pid, uid, gid), eivät
   kehyksen kentistä.
2. **Elinikä ja uudelleenkäynnistys.** `lab/peer/liveness.py` ja supervisorin
   omistajavaihe: pysyvä HostGate-omistaja, yksinomainen salpa, hylätty
   omistaja, jäännösrivit sekä tuore run ID ja attempt uudelleenkäynnistystä
   varten.
3. **Todisteet, tämä commit.** `lab/peer/evidence.py`,
   `lab/peer/__main__.py` ja `tests/test_peer_evidence.py`.

Supervisoriin tuli tämän commitin myötä kolme mitattavaa jälkeä, jotka eivät
ole uusia päätöksiä: jokainen viestirivi kantaa sequenssin, jokainen
päätöskehys kantaa vastaanottajan oman aikaleiman ja jokainen lapsi kantaa
pysäytysaikaleimaansa. Neljäs muutos on käyttäytymisen korjaus, ja se koskee
paikallista päätösväliä:

`sent_ns` tallentaa sequenssen **ensimmäisen** lähetyksen, ei viimeistä.
Uudelleenkäyttö lähettää saman sequenssen kahdesti, ja vastaanottajan
ensimmäinen päätös seuraa ensimmäistä lähetystä. Viimeinen
jääntämä olisi saanut aikaan, että paikallinen päätösväli näkyi negatiivisena,
ja negatiivinen väli ei ole mittaus.

## Mitä jäi tarkoituksella ulkopuolelle

- Ei vapautuspolkua. Jokainen raportti kantaa `release=False`. Pääsy on auki
  vain siinä tapauksessa, jossa puhdas ajo sen ansaitsee; muulla se on
  suljettu, eikä hiljaisuus avaa sitä.
- Ei väitettä gVisorista, runsc:sta tai tuotannon todennuksesta.
- Ei uusia riippuvuuksia, ei verkkoa, ei oikeuksien korotusta, ei shell-syötettä
  eikä ympäristömuuttujia.
- STOPia ei toimiteta ennen fsync-seisokkia. Se raportoidaan mitattuna aukkona
  ja kapeana jatkotoimena alla, ei toteutettuna muutoksena.
- Yhteisiä tiedostoja ei muutettu eikä backlogia muokattu. Tilan suositus on
  alla.
- Raakalokia, konekohtaisia tuloksia eivätkä tietokannat kuulu committiin.
  Kaikki syntyvä aineisto on `out/`-hakemistossa, jota `.gitignore` jo ohittaa.

## Rajapinta ja käyttöesimerkki

```bash
python3 -B -m lab.peer          # ei argumentteja, ei ympäristömuuttujia
```

Ajaja lukee ainoastaan kiinteän allowlistin (`lab/peer/scenarios.py`). Mikä
tahansa argumentti hylätään sanomalla miksi, ja poistutaan numerolla 4. Kaikki
tuotos kirjoitetaan mode 0700 -hakemistoon `out/peer/`:

- `out/peer/evidence.json` — sanavoitu yhteenveto: kyvyt, kuljetus, isäntä,
  tapausrivit, nimittäjät, enimmäisvälit, puuttuvat mittaukset, ohitetut
  tapaukset, oma sopimus ja toistot.
- `out/peer/<tapaus>/report.json` — yhden tapauksen raportti.
- `out/peer/repeat/<n>/` — kymmenen erillisen prosessin toistoa.

Poistumiskoodit: `0` kaikki tapaukset ajettu ja täsmäävät allowlistin
odotusta; `2` jokin OS-ominaisuus puuttuu, ja syy sekä toimi tulostetaan ja
kirjoitetaan tiedostoon; `3` tapaus poikkeaa odotuksestaan tai oma sopimus ei
pidä; `4` argumentteja käytetty.

`real_ipc` on mittaus, ei väite. Se on tosi vain, jos raportti osoittaa
socketyypin `seqpacket` tai `stream`, `peercred`-tuen sekä kuljetuksessa että
kyvyissä, jokaisella lapsella prosessitunnuksen, vähintään yhden mitatun
poistumisaikaleiman ja lopetustarkkailun (`pidfd` tai rajattu `join`).
`kernel_credentials_observed` raportoidaan erikseen: kielteinen tapaus voi
hylätä petturin oikealla sockella ja silti jäädä ilman sitä mittaa. Tämä puute
on aukko, ei simulointi.

## Mitä mitattiin

Neljä väliä, kukin omalla päätepisteellään. Mikään ei johdu toisesta eikä niitä
lasketa yhteen. Aikaleimat ovat CLOCK_MONOTONIC-nanosekunteina. Kolme prosessia
jakavat saman kellon, minkä vuoksi `producer_stamps_comparable` mittaa tämän
väitteen jokaisesta raportista: tuottajan oma lähetysaikaleima ei saa olla
valvojan kuittausta myöhempi.

| Väli | Alku | Loppu |
|---|---|---|
| `work_to_observation_ns` | `started_ns` | `first_observation_ns` |
| `observation_to_decision_ns` | `producer_sent_ns` | `decision_receiver_ns` |
| `decision_to_receipt_ns` | `decision_receiver_ns` | `decision_receipt_ns` |
| `stop_to_exit_ns` | `stop_ns` | `exit_ns` |

Paikallisen päätösvälin alku on tuottajan oma aikaleima, ei valvojan
havaintokuittaus. Valvoja saa tiedon havainnosta omasta kanavastaan, ja se voi
tulla vastaanottajan päätöksen jälkeen; silloin väliä ei voi mitata näistä
kahdesta leimasta. Havainto ja päätös sidotaan toisiinsa kehyksen sequenssilla,
ja sequenssia ei numeerita uudelleen puutteen paikkaamiseksi.

Väli, jonka molemmat leimat ovat läsnä mutta joka ei ole silti vertailukelpoinen,
jää `None`-arvoiseksi, ja molemmat leimat nimetään `missing`-listalle.
Puuttuvaa mittaa ei pyöristetä nollaksi.

## Tulokset

| Koe ja komento | Odotus | Toteutunut tulos | Ympäristö ja rajat |
|---|---|---|---|
| Oma testisarja (`tests/test_peer_evidence.py`) | ei epäonnistumisia, ei ohituksia | 38/38 OK, 0,09 s | synteettiset raportit; yksi testi synnytti oikean aliprosessin |
| `make test` | ei epäonnistumisia | 287/287 OK, 12,1 s | Python 3.14.4, Linux x86-64 |
| `make review` | poistumiskoodi 0 | 0; 287 testiä plus seitsemän katselmointisarjaa | sisältää `make test`, worktree-tarkistukset ja katselmointiskriptit |
| `make compare-history` | poistumiskoodi 0 | 0 | kolme historiallista commitia, joissa ero on odotettu: kolme vanhentunutta versiotesitettä sarjaa kohti |
| `make verify` | poistumiskoodi 0 | 0 | `make test` ja `lab.matrix --repeats 10` |
| Vastaanoton lab | poistumiskoodi 0 | 0 | `PYTHONPATH=. python3 -B reviews/4846e9c/receiver_review_0884d58.py --lab` |
| `python3 -B -m lab.peer` | poistumiskoodi 0 | 0; 19/19 tapausta, 10/10 toistoa, 8,75 s | ei ohitettuja, ei estoa, ei poikkeamaa |
| Kielteinen kontrolli: argumentti | hylkäys | poistumiskoodi 4, tiedostoja ei luotu | |
| Kielteinen kontrolli: puuttuva SO_PEERCRED | esto, koodi 2 ja toimi | poistumiskoodi 2; toimi "run on a host whose kernel exposes SO_PEERCRED" | kykyjen mittaus korvattu testissä |
| Kielteinen kontrolli: tapaus ulkopuolella allowlistia | tulos, ei kaatumista | "invalid_frame: case is not allowlisted" | |
| Ajamattomat kokeet | | `make preflight`; `make backlog`; `reviews/c1-4846e9c/crosscheck.py`; `reviews/2e5c258/n1_detail.py`; loput `reviews/`-puusta | `make preflight` vaatii runsc-binäärin ja `RUNSC_SHA256`, joita ei tällä koneella ole. `make backlog` kirjoittaa jaetun `docs/backlog.html`, ja yhteiset tiedostot pidetään ennallaan. Loput katselmointiskriptit ovat historia-aineistoa eikä niitä kuulu tähän korttiin. |

### Nimittäjät, puutteet ja enimmäisvälit

Yksi ajo jokaista tapausta kohti plus kymmenen erillisen prosessin toistoa
`expected_child`-tapauksesta. Ohitettuja tapauksia ei ollut (`skipped` on
tyhjä), estettyjä ominaisuuksia ei ollut (`blocked` on tyhjä) ja poikkeamia
sallitusta odotuksesta ei ollut (`divergences` on tyhjä).

| Väli | Mitattu | Enimmäinen | Ilman seisokkitapausta |
|---|---|---|---|
| `work_to_observation_ns` | 12/19 | 2 931 088 ns (2,931 ms), `clean_close` | 2 931 088 ns, 11 tapausta |
| `observation_to_decision_ns` | 10/19 | 1 515 210 339 ns (1,515 s), seisokki | 10 454 719 ns (10,455 ms), `owner_death_restart`, 9 tapausta |
| `decision_to_receipt_ns` | 10/19 | 125 451 ns (0,125 ms), seisokki | 82 771 ns (0,083 ms), `critical_storage_fault`, 9 tapausta |
| `stop_to_exit_ns` | 19/19 | 1 523 853 440 ns (1,524 s), seisokki | 10 851 703 ns (10,852 ms), `clean_close`, 18 tapausta |

Kaksi enimmäisarvoa ylittää sekunnin, ja molemmat ovat peräisin
`stop_during_storage_stall`-tapauksesta, jonka kesto `stall_ms: 1500` on
tarkoituksellinen ruisku. Ne eivät ole viiveväittämiä oikeasta
suoritusaikasta, minkä vuoksi taulukossa on myös sarake, jossa tuo tapaus on
jätetty pois. `decision_to_receipt_ns`-enimmäisarvo tulee myös tuosta
tapauksesta, mutta se on alle 0,13 ms. Nämä luvut ovat yhden ajon tuloksia
yhdessä koneessa: ne vaihtelevat ajosta toiseen eivätkä ole mittapisoja.

Puuttuvat mittaukset on laskettu per aikaleima, ei per tapaus:
`first_observation_ns` 7, `producer_sent_ns` 9, `decision_receiver_ns` 9 ja
`decision_receipt_ns` 9. Nämä ovat kielteisiä tapauksia, jotka eivät yletä
mihinkään päätökseen. Puute on nimetty `missing`-listalla, ei pyöristetty
nollaksi.

Muut nimittäjät: 39 lapsen poistumaa, joilta sekä pysäytys että poistuminen
mitattiin; 12 raporttia, joissa tuottajan oma aikaleima oli verrattavissa
valvojan kuittaaman sequenssin kanssa; 0 raporttia, joka olisi poikennut siitä.
`real_ipc` piti 19/19 ja toistoissa 10/10.

Toistoissa ei ollut puuttuvia mittauksia. Enimmäisvälit:
`work_to_observation_ns` 2 561 124 ns, `observation_to_decision_ns`
10 266 887 ns, `decision_to_receipt_ns` 103 941 ns ja `stop_to_exit_ns`
9 997 275 ns.

Ajajan oma sopimus piti neljässä kohdassa: jokainen raportti osoittaa oikeaa
IPC:tä, mikään raportti ei vapauta, mikään raportti ei ollut estetty, ja
missään raportissa tuottajan aikaleima ei ollut ristiriidassa valvojan
kuittauksen kanssa.

## Yhteensopivuus

Ajaja ja todisteet käyttävät Pythonin standardikirjastoa (`os`, `json`,
`platform`, `shutil`, `sys`, `pathlib`, `time`) sekä omia moduuleja `lab/peer/`
ja `controller.policy`. Uusia riippuvuuksia ei ole. Olemassa oleva
sopimustesti `test_no_experiment_module_imports_a_runtime_or_a_shell`
tarkistaa jokaisen `lab/peer/`-moduulin — paitsi supervisoria, joka synnyttää
vain omat lapsiprosessinsa — että mistään ei löydy `os.system`, `shell=True`,
`requests` eikä `urllib`.

Ainoa alustariippuvuus on Linux: `AF_UNIX`, `SO_PEERCRED`, `pidfd_open` ja
`pidfd_send_signal`. Jos jokin niistä puuttuu, ajaja ilmoittaa eston
poistumiskoodilla 2 ja toimintaohjeella eikä yritä kiertää sitä.

## Todettu rajoitus: STOPia ei toimiteta fsync-seisokin aikana

`stop_during_storage_stall` ruiskuttaa 1500 ms:n fsync-seisokin ja merkitsee
sekä seisokin alun että STOPin lähetyksen samaksi CLOCK_MONOTONIC-arvoksi:

    stall_entered_ns = stop_sent_ns = 26054993862311

Vastaanottaja ei voinut reagoida STOPiin sen aikana, koska se lukee
pysäytyspyynnön vasta sen jälkeen, kun sen sisällä ollut kestävä kirjoitus on
palannut. Raportin seuraukset: `stop_before_storage_possible` on `false`, yksi
rivi jäi tallenteeseen (`residual_rows = 1`) ja `stop_reason` on
`receiver_exited`. Valvoja toimi ohjeensa mukaisesti: `supervisor_action` on
`STOP_AND_QUARANTINE`, `stop_visible` ja `gap_visible` ovat tosia, ja pääsy
pysyi suljettuna.

Aukko on mitattu ja nimetty, ei korjattu hiljaisuudessa. `stop_delivery`-lohko
kantaa sekä aukon kuvauksen että yhden ehdotetun jatkotoimen:
`future_callback` on vastaanottajan callback, joka kutsutaan silloin kun kestävä
kirjoitus aloitetaan ja ennen fsynciä, jolloin pysäytyspyyntö voitaisiin
toimittaa sen ollessa vielä käynnissä. **Tätä ei toteuteta tässä kortissa:** se
muuttaisi vastaanottajan kehyksiä ja ansaitsee oman korttinsa. Sama seisokki
tuottaa myös kaksi enimmäisväliä, `observation_to_decision_ns` ja
`stop_to_exit_ns`, eivätkä ne ole viiveväittämiä.

## Ympäristö

- Linux 7.0.0-48-generic, x86_64, glibc 2.43
- Python 3.14.4, `pidfd` käytettävissä
- kyvyt: `seqpacket`, `stream`, `peercred` (12 tavun credential-lohko) ja
  `ancillary` — kaikki tosia
- kuljetus: `seqpacket`, `peercred` tosi, ei pituusprefixiä, ei alennusta;
  perustelu "SOCK_SEQPACKET preserves message boundaries"
- ajonaikainen taso: `simulation`, ei runsc-gVisoria
- aineisto on synteettistä: ei oikeaa telemetriaa, ei tuotantoaineistoa, ei
  verkkoa, ei salaisuuksia

## Soveltamisraja

Tulokset pätevät vain tähän laboratorioon: yhteen Linux-isäntään,
synteettiseen tuottajaan, `simulation`-tasoon ja yllä mainittuun kuljetukseen.
Ne eivät oikeuta väittämään mitään gVisorista, runsc:sta, tuotannon
todennuksesta eikä oikeasta kuormasta. Testien läpiminen ei vapauta
agenttityötä eikä avaa vientiä.

## Katselmoijan toistettava tarkistus

```bash
git merge-base --is-ancestor 7f46ec0f0d99bcfc0182f73fbe691be938840302 HEAD
make test                             # odotettu 287/287
python3 -B -m lab.peer                # odotettu poistumiskoodi 0
python3 -B -m lab.peer --anything     # odotettu poistumiskoodi 4
```

Tärkein kielteinen tapaus, joka ei saa muuttua läpäiseväksi, on
`same_uid_impostor`: saman uid:n saapunut väärä prosessi on hylättävä oikealla
kuljetuksella, ja sen on pysyttävä arvoissa `identity_verified = false`,
`admission = closed` ja `release = false`. Testi
`test_a_negative_case_still_uses_real_ipc` pitää sen erillään siitä: puuttuvat
luottamatiedot ovat oma auktonsa, eivät simulointi.

## Tilan suositus

Backlogia ei muokattu. Suositus omistajalle:

1. STOP-toimitusaukon kapea jatkotoimi, eli vastaanottajan callback kestävän
   kirjoituksen alussa ennen fsynciä. Se on ainoa havaittu aukko, joka vaatii
   kehyksien muutoksen, ja se ansaitsee oman korttinsa.
2. `docs/lab-results.md` ja `docs/results/` ovat yhteisiä tiedostoja. Jos
   niiden mitattujen lukujen halutaan näkyvän siellä, se on erillinen muutos
   yhteiseen tiedostoon ja vaatii omistajan suostumuksen.
