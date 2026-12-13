# W02 · Qwen · Q3b · Riippumaton pysäytyskoe (1.7)

**Työhaara** `w02/qwen-q3b` · **lähtöcommit**
`0a65e11d3a7a872ce62731dc0955d1d8c6a65913`
**Tekijä** Qwen-agentti · **kortti** [reviews/w02/QWEN_NEXT.md](../../reviews/w02/QWEN_NEXT.md)
osi B · **tila** valmis katselmoitavaksi

Lopullinen commit-tiiviste ilmoitetaan erillisessä viestissä: sitä ei voi
kirjata samaan committiin, jonka se yksilöi. Tässä ei ole yhdistämistä,
gettiä eikä pushia. Aikaisempi luovutus [qwen.md](qwen.md) ja riippumattomat
katselmointisarjat säilytettyinä ennallaan.

## Mitä muuttui

1. **Labpaikalliset kehykset.** `lab/peer/protocol.py` sai neljä uusia
   control-kehystä (`work_request`, `grant`, `denial`, `quiescent`) tiukalla
   validoinnilla molempiin suuntiin: sekvenssi on aidosti positiivinen
   kokonaisluku, grant-tunnus on 32-hex, kiellön syy on kiinteä sanasto ja
   `quiescent` vaatii completed-, last_sequence- ja receiver_ns-kentät.
   Tuntematon kehys taittuu edelleen. Ydin ei muuttunut.
2. **Synteettinen kiinteä työntekijä.** `lab/peer/worker.py`: uusi lapsi,
   jonka skripti valitaan nimellä kiinteästä allowlistista
   (`hold_quiesce`, `single_then_wait`, `critical_sequence`,
   `wrong_attempt`). Ei komentorivityösyötettä, ei isäntätilaa. Jokainen
   luettu viesti on rajattu absoluuttiseen budjettiin; jokainen kuittaus
   tarkistetaan vastaanotettua kehystä vasten. Puuttuva vastaus on mitattu
   lapsen virhe kiinteällä syyllä, ei hiljainen onnistuminen.
3. **Pysäytyskoe.** `lab/peer/stop_probe.py`: argumentiton ajaja
   (`python3 -B -m lab.peer.stop_probe`). Mitään argumentteja ei lueta:
   varianttaulukko on ainoa syöte. Valvoja on riippumaton prosessi, joka
   sulkee testilupauksen sen ollessa estetty, tarkistaa jokaisen
   hyväksytyn yhteyden ytimen luottotiedoista ennen tervehdystä, pitää
   itsellään ajastimen ja pysyy vastauskykyisenä myös silloin kun
   rekisteröimätön vertainen jymähtää ennen tervehdystä tai lähettää
   keskeneräisen kehyksen.
4. **Testit.** `tests/test_peer_stop_probe.py`: uudet kehykset molempiin
   suuntiin, tuomiot puhtaina funktioina mitatuista raporteista (aukko,
   ristiriita ja puuttuva kuittaus pysyvät aukkona) ja rajatut live-kokeet
   yksityisessä hakemistossa.

Yhteisiä tiedostoja ei muutettu eikä backlogia muokattu. Uusia
riippuvuuksia, verkkoa, oikeuksien korotusta eikä shell-syötettä ei ole.

## Miten ajetaan

```bash
python3 -B -m lab.peer.stop_probe   # ei argumentteja
```

Tuotos kirjoitetaan mode 0700 -hakemistoon `out/stop-probe/probe-<satunnainen>/`
(`summary.json`). Poistumiskoodit: `0` kaikki invariantsit pitävät; `2`
OS-ominaisuus puuttuu (syy ja toimi tulostetaan); `3` poikkeama; `4`
argumentteja käytetty. Aikaisempia ajoja ei poisteta eikä uudelleenkäytetä.

## Mitä mitattiin

Viisi varianttia, kukin kolme erillisen prosessin toistoa (yhteensä 15
ajoa, yksi yritys per mittaus, sama CLOCK_MONOTONIC-kellodomaani):

| Variantti | Todistus |
|---|---|
| `healthy_control` | myönnetty havainto, kielto, työntekijän oma hiljeneminen ennen varastoinnin paluuta; pysäytys vasta ikkunan ulkopuolella |
| `independent_stop` | sulkeminen, pysäytys ja kieltäminen järjestyksessä viiveen sisällä; hiljeneminen mitattu ennen varastoinnin paluuta |
| `lost_ack` | rivi kestävä, kuittaus kadonnut: vaikutus `None` (tuntematon, ei false), pääsy suljettu, jäännös tallentunut |
| `wrong_attempt` | rekisteröimätön attempt: ei kuittausta, ei kestävää riviä, vaikutus `False` |
| `critical_replay` | kriittinen varastovirhe-polku alkuperäisin kehyksin; ensimmäinen STOP-esikatselmus sequenssissa 2 sidottuna lähetys–kuittaus-pariksi; vaikutus `False` (mitattu poissaolo) |

Hiljeneminen on työntekijän oma kuittaus ytimen luottamatoksiin sidotun
kanavan yli: vastaanottajan aikaleima, lähetys, EOF ja myöhempien
kirjoitusten puute eivät yksinään todista sitä. Jo valtuutettu toimi saa
viimeistellä kiellon jälkeen; sen vastaus lasketaan erikseen
(`ack.receiver_sends` vs `ack.worker_receipts`), ei piiloteta. Epäselvä
mitta on `None`, ristiriita lippu (`contradiction`), puute ei ole nollaa.
Pääsy on suljettu oletuksena eikä avaudu koskaan.

## Tulokset

| Koe ja komento | Odotus | Toteutunut tulos | Ympäristö ja rajat |
|---|---|---|---|
| Oma testisarja (`tests/test_peer_stop_probe.py`) | ei epäonnistumisia | 20/20 OK, 1,9 s | Python 3.14.4, Linux x86-64 |
| `make test` | ei epäonnistumisia | 493/493 OK, 17,6 s | sisältää uuden sarjan |
| `python3 -B -m lab.peer.stop_probe` | poistumiskoodi 0, 15/15 | 0; 15/15 OK, 0 poikkeamaa | seqpacket + SO_PEERCRED |
| Kielteinen kontrolli: argumentti | hylkäys, koodi 4 | koodi 4, ei tiedostoja | |
| Kielteinen kontrolli: tuntematon kehys | hylkäys | `invalid_frame` | unit-testi |

Nimittäjät yhteenvedosta: `trials_expected` 15, `trials_run` 15,
sulkemat viiveen sisällä mitattu 9 (kolme positiivista kontrollia × 3),
hiljeneminen mitattu 6, vaikutukset 6 tosi / 3 tuntematonta / 6 epätosi,
`divergences` tyhjä. `release=false`, `percentiles_claimed=false`,
`terminal_release=false`. Yhteenvedon SHA-256 ja tarkat polut ilmoitetaan
luovutusviestissä, eivät tässä tiedostossa.

## Ydinajan kuilu ja pienin API-ehdotus

Ytimessä ei ole callbackia eikä tapahtumaa varastoinnin päätöksen ja
todellisen appendin paluun välillä, siksi sulkeminen mitattiin
labpaikallisella rajatulla pre-append-ikkunalla (`stall_ms`), ei
valvojaviestivyöhykkeellä. Ehdotus erilliseksi, minimaaliseksi
jatkotoimelle: ydin julkaisee yhden kutsukertaisen
`on_storage_returned()`-signaalin samassa prosessissa; pysäytyskoe
korvaisi silloin vain `stall_ms`-ruiskun tällä mitatulla signaalilla.
Tätä ei toteutettu tässä kortissa.

## Rajaukset

- Ei vapautuspolkua, ei D6-prosenttiylimäärää, ei tuotantoaineistoa.
- `out/` on väliaikaista ja `.gitignore` ohittaa sen; raakalokit eivät
  kuulu committiin.
- `.vscode/settings.json` on konokohtainen IDE-jäännös, joka ei ole tästä
  työstä eikä kuulu committiin; se estää sanattoman
  `git status --porcelain` -tarkistuksen, jos se on työpuussa.
- Todellinen runsc-koe on erillisen laboratorioympäristön työ; tätä
  koetta ei voitu ajaa siellä.