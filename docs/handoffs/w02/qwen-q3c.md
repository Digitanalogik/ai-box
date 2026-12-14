# W02 · Qwen · Q3c · Voiko valvoja havaita työntekijän poistumisen ennen varastoinnin jatkamista?

**Työhaara** `w02/qwen-q3c` · **lähtöcommit**
`4defe3b56784e4e56e7e77d7a7970d39bbecd36e`
**Tekijä** Qwen-agentti · **kortti** [reviews/w02/QWEN_Q3C.md](../../reviews/w02/QWEN_Q3C.md)
**tila** valmis katselmoitavaksi

Lopullinen commit-tiiviste ilmoitetaan erillisessä viestissä: sitä ei voi
kirjata samaan committiin, jonka se yksilöi. Tässä ei ole yhdistämistä,
gettiä eikä pushia. Aikaisemmat luovutukset ja katselmointisarjat
säilytettyinä ennallaan.

## Mitä muuttui

1. **Labpaikalliset kehykset (lisäävä).** `lab/peer/protocol.py` sai kolme
   uutta control-kehystä (`barrier`, `barrier_go`, `append_return`) tiukalla
   validoinnilla molempiin suuntiin. Q3b:n kehykset ja ydin muuttumattomina;
   mikään näistä ei tavoita työntekijää eikä avaa pääsyä.
2. **Synteettinen kiinteä työntekijä.** `lab/peer/exit_worker.py`: oma
   lapsi, jonka skripti valitaan nimellä allowlistista
   (`exit_after_report`, `abort_after_report`, `false_report`,
   `partial_frame`). Elinikärajoitettu handle; poistuma raportin
   jälkeen tai ennen kuittausta; ei isäntätilaa, ei shell-syötettä.
3. **Rajapintavastaanotin.** `lab/peer/exit_receiver.py`: pitää
   yhden odottavan kirjoituksen rajatulla pre-append-rajalla, ilmoittaa
   valvojalle ja odottaa nimenomaista jatkoa (`barrier_go`) tai peruutusta
   (`stop_request`). Kirjaa rajan, luvan, kirjoituksen paluun ja sinetin
   erikseen; käyttää oman laboratorion kehystä todellisen appendin
   enter/return-havaintoihin.
4. **Poistumiskoe.** `lab/peer/exit_probe.py`: argumentiton ajaja
   (`python3 -B -m lab.peer.exit_probe`). Seitsemän varianttia, kukin kolme
   erillisen prosessin toistoa. Valvoja on riippumaton prosessi, joka pitää
   itsellään ajastimen ja havaitsee työntekijän poistuman pidfd-tuodulla
   exited-koodilla; lähetys, oma raportti, socket-EOF ja vastaanottajan
   poistuma eivät ole poistumatotisteluja.
5. **Testit.** `tests/test_peer_q3c.py`: 29 testiä kolmessa kerroksessa —
   kehykset molempiin suuntiin ja allowlistit, tuomio puhtaanafunktiona
   mitatuista raporteista (järjestys, ristiriita, tyyppisotku, puuttuva
   avain pysyvät aukkona) ja rajatut live-kokeet yksityisessä hakemistossa.

Yhteisiä tiedostoja ei muokattu paitsi `lab/peer/protocol.py` (lisäävä,
testatut kehykset); backlogia, jäätettyjä testeitä, hyväksyntöjä, politiikkaa,
arviointeja eivätkä aiemmat luovutukset muuttuneet. Uusia riippuvuuksia,
verkkoa, oikeuksien korotusta eikä shell-syötettä ei ole.

## Miten ajetaan

```bash
python3 -B -m lab.peer.exit_probe   # ei argumentteja
```

Tuotos kirjoitetaan mode 0700 -hakemistoon `out/exit-probe/exit-<satunnainen>/`
(`summary.json`, skeema `lab.peer.exit_probe_summary/1`). Poistumiskoodit:
`0` kaikki invariantsit pitävät; `2` OS-ominaisuus puuttuu (syy ja toimi
tulostetaan); `3` poikkeama; `4` argumentteja käytetty. Aikaisempia ajoja
ei poisteta eikä uudelleenkäytetä.

## Mitä mitattiin

| Variantti | Todistus |
|---|---|
| `paired_exit` | työntekijä poistuu puhtaasti raportin jälkeen; poistuma havaittu pidfd:llä aidosti ennen lupaa kirjoittaa; kirjoitus palaa; yksi rivi kestävä |
| `paired_alive` | sama raportti, työntekijä jää elämään deadlinein yli; valvoja peruu; nolla riviä; peruutus mitattu |
| `contradictory_report` | raportti väittää completed=1, kuittausta nolla; ristiriita lippu, ei nollattu |
| `partial_frame` | rekisteröity vertainen lähettää keskeneräisen kehyksen virtapolulla; framing-kieltäys, ei kirjoituksia |
| `lost_ack` | rivi kestävä, kuittaus kadonnut; vaikutus `None`, pääsy suljettu, sinettiä ei |
| `wrong_attempt` | rekisteröimätön attempt: ei kuittausta, ei kestävää riviä, peer_binding-kieltäys |
| `critical_replay` | kriittinen varastovirhe-polku; kaksi epäonnistunutta appendiä, yksi rivi ja yksi kuittaus; STOP-sinetti täydellinen |

Nimittäjät yhteenvedosta: `trials_expected` 21, `trials_run` 21,
`rows` 21, rajaa mitattu 9 (kolme positiivista kontrollia × 3), lupia
mitattu 6, peruutuksia mitattu 3, aktiivisia lupia odotettu 9,
puhtaita poistumia havaittu 18 (kolme `lost_ack`-työntekijää poistuvat
tahallisesti virhekoodilla 1), ristiriitoja lippu 3. Vaikutukset:
0 tosi / 0 epätosi / 21 tuntematonta. `divergences` tyhjä.
`release=false`, `percentiles_claimed=false`, `terminal_release=false`,
`task_1_7_verified=false`, `independent_quiescence_verified=false`.

Kontrollit: `paired_exit` toistetaan kortin mukaisesti; väärän attemptin
kuittaus, kadonnut kuittaus, ristiriitainen raportti, kriittinen toisto
varastovirheen jälkeen ja osittainen kehys omana varianttinaan; kielteiset
kontrollit (järjestys, kaksoislupa, tyyppisotku, puuttuva avain,
ristiriita, vapautus, isot kirjaimet tunnisteessa) unit-testeissä.

## Tulokset

| Koe ja komento | Ennen (`4defe3b`) | Jälkeen | Ympäristö ja rajat |
|---|---|---|---|
| `make test` | 583 löydettyä, OK | 612 löydettyä (29 uutta), OK | Python 3.14.4, Linux x86-64 |
| `make review` / `compare-history` / `verify` | OK | OK | ei muutoksia |
| `python3 -B -m lab.peer.stop_probe` | 15/15, koodi 0 | 15/15, koodi 0 | Q3b toistettavissa |
| `python3 -B -m lab.peer.exit_probe` | (ei ole) | 21/21 OK, koodi 0, poikkeamia 0 | seqpacket + SO_PEERCRED + pidfd |
| `reviews.w02`-tarkistimet (jäädytetty) | 6 OK | 6 OK | ei muutettu |
| Kielteinen kontrolli: argumentti | hylkäys, koodi 4 | koodi 4, ei tiedostoja | unit-testi |

Ohitetut tarkistukset: dokumentoidut P4/N4-katselmusohitukset ennallaan;
uusia ohituksia ei. Epäonnistuneita testisarjoja ei.

Yhteenvedon SHA-256 ja tarkat polut ilmoitetaan luovutusviestissä, eivät
tässä tiedostossa.

## Ydinajan kuilu ja mittausraja

Ytimessä ei ole callbackia varastoinnin päätöksen ja todellisen appendin
paluun välillä (sama kuilu kuin Q3b:ssä). `append_return` on laboratorion
kehyksen havaitsema todellisen `queue.append`-paluu; fsync-viivettä ei
mitattu eikä väitetä. Rajapinta-ikkuna on labpaikallinen, ei ydincallback.
Tätä ei korjattu tässä kortissa.

## Rajaukset

- Ei vapautuspolkua, ei D6-prosenttiylimäärää, ei tuotantoaineistoa, ei
  todellista agenttia, mallia, VMää eikä julkaisua.
- `out/` on väliaikaista ja `.gitignore` ohittaa sen; raakalokit eivät
  kuulu committiin.
- Todellinen runsc-koe on erillisen laboratorioympäristön työ; tätä koetta
  ei voitu ajaa siellä.
