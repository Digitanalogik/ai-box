# W02 · VM-0a v1:n riippumaton katselmus

13.12.2026 · **Palautetaan rajattuun jatkokehitykseen.** Säilytä korjausehdotus omalla haaralla. Yhteinen master on edelleen 7f46ec0. Ei käynnistys-, yhdistämis- tai vientilupaa.

## Päätös keräyksestä

Epäonnistuneen, epäselvän tai väärään lähteeseen sidotun tapauksen jälkeen ainoa seuraava pyyntö on paikallinen `PRESERVE`. Säilytä jo vastaanotetut havainnot, puutteet ja yksityiset aineistot. Vieraalta ei enää haeta mitään. Myös jälkikäteen syötetty luvaton keräystieto säilyy tositteena ja kirjautuu vaaralliseksi siirtymäksi. Oikea säilytyskuitti päättää käsittelyn. Vain onnistunut pari sallii yhden lukukeräyksen muuttumattomalla VM-tunnisteella. Ennen oikeaa käyttöä omistussidos on tarkistettava uudelleen.

Alkuperäinen v1 sai epäluotettavan tapausvastauksen jälkeen pyytää keräystä. Väärästä lähteestä tullut keräysvastaus ei kuluttanut yritystä. Kaksoisvirhe tuotti kymmenen COLLECT- ja viisitoista PRESERVE-pyyntöä ennen simulaattorin 32 askeleen rajaa. Korjattuna sama tapaus tuottaa nolla keräystä, yhden säilytyksen, päätöksen BLOCKED ja pysähtyy. Korjaus tarvittiin sekä pyyntöjen valintaan että vastaanotettujen havaintojen tarkistukseen. Simulaatiossa ei ollut yhteyttä virtuaalikoneeseen.

## Todennus

| Näyttö | Clauden alkuperäinen v1 | Katselmointihaara |
|---|---|---|
| Tiedostot | 23 uutta tiedostoa ja erillinen SHA256SUMS, ei korvauksia | 17 uutta testiä ja alla olevat rajatut muutokset |
| Python 3.12.16 ja 3.13.5, koko testistö | 265 kummallakin | 282 kummallakin |
| VM-0-testit | 94, joista 6 lähtöversiossa | 111 |
| Vanha matriisi | 26/26 synteettistä vertailua | 26/26, sama tuloste |
| Kolme syötemuutossilmukkaa | 3 478 BLOCKED ja 46 INCOMPLETE | 3 504 BLOCKED ja 20 INCOMPLETE |
| Kahden Linux-labran tulokset | 33 ajoa kummassakin, 20 välitettyä kieltoa | samat määrät |
| Vastaanotin | 122/122, 31 HOLD, 2 STOP, 0 uutta ajoa | samat määrät |
| Julkaisuprofiili | PIN_EMPTY | PIN_EMPTY |

Lähtötestejä oli 177. Molemmilla versioilla make review, make compare-history ja make verify palauttivat 0. P4 ja N4 ovat erillisten katselmusajojen dokumentoituja ohituksia. Vanhoissa 106, 126 ja 147 testin sarjoissa oli kussakin odotetut kolme vanhan versiontulosteen eroa. Historiavertailu onnistui juuri tämän takia. Kaikki 3 524 syötemuutosta päättyivät ilman poikkeusta ja tarjosivat vain säilyttämistä. Niissä syötettiin kokonaisia havaintosarjoja ilman säilytyskuittia. Ne eivät tutki jokaista keskeneräisen ajon toimintapyyntöä.

[Ajotiedot](results.json), [ennen](before.json), [jälkeen](after.json), [lähdekoodin tiivisteet](source.json) ja [Linux-prosessikokeen rajattu tulos](ipc.json) erottavat simulaation, käyttöjärjestelmähavainnon ja lähdetarkistuksen toisistaan. Käyttöjärjestelmä oli Debian 13, Linux 6.18.64 x86-64, tavallinen käyttäjä. Bubblewrap-koe ei havainnut luonnollista liitoskieltoa eikä suorittanut karanteenia.

## Mitä haarassa muutettiin

- 7ca534d tuo alkuperäiset 23 tiedostoa sellaisinaan. Luovutusmuistio kuvaa tätä versiota. Se säilyy historiallisena.
- 0dfa5d8 korjaa säilytyksen, keräyksen tilan ja myöhäisen tapahtuman käsittelyn. Yksi v1-testi muutettiin vastaamaan nimenomaista päätöstä. Lähtöversion testit säilyivät.
- 828d75b käyttää olemassa olevaa 2 MiB:n tavurajaa, tarkistaa puuttuvan ja jäsentämättömän istuntoluettelon, käynnistysprofiilin tunnisteet, tiedostotiedot, inventaarion, tyypit, tarkistustiedoston tiivisteen yhtäläisyyden parin yli, aikasarjan järjestyksen ja virheellisen syylistan. Raja koskee metadatan jäsennystä. Koko syötteen koon rajaaminen jo ennen tiivistämistä on tulevan lukijan tehtävä.

## Kaksi lähdekoodin asettamaa ehtoa

1. [Julkaisu](https://github.com/gvisor/gvisor/releases/tag/release-20261207.4) vastaa lähdeversiota 45c1d7d9be43d6c6f93656c5abe3b507d6073f59. [AMD64](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/seccheck/metadata_amd64.go#L242-L245) rekisteröi numerot 0–471. [Tulon ja paluun rekisteröinti](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/seccheck/metadata.go#L221-L242) ja [tulostus](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/cmd/trace/metadata.go#L50-L70) antavat jo 944 raakaa riviä eli 202 268 ASCII-tavua. Projektioni, jossa on lisäksi seitsemän nimettyä riviä ja otsikot, on 203 094 tavua. Vanha raja oli 65 536 merkkiä. Tämä on laskettu otos. Oikean ohjelman koko tulostetta ei mitattu.
2. [Ohjain](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/sandbox/sandbox.go#L439-L450) kutsuu [alustusta](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/boot/sentryapi/seccheck.go#L53-L57) ennen hiekkalaatikkoprosessin luomista. [Yhteys ja kättely](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/seccheck/sinks/remote/remote.go#L80-L110) tehdään silloin. [Kahva luovutetaan](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/sandbox/sandbox.go#L1377) eteenpäin. [Linuxin Unix-pistokkeissa](https://man7.org/linux/man-pages/man7/unix.7.html) yhteyden tunnistetieto ja viestikohtainen tieto vastaavat eri kysymyksiin. Kahdella nimettömällä paikallisella pistokeparilla, STREAM ja SEQPACKET, yhteystieto osoitti vanhempaan ja viestin tunniste lapseen. Tämä on yhden Linux-ympäristön esimerkki. gVisorin lähettävä prosessi, sen elinkaari ja tunnistustapa on vielä mitattava vierasjärjestelmässä. Pelkkä UID 0 tai yhteyden avaajan tunniste ei riitä.

## Mikä estää yhdistämisen

Tarkistin yhdeksän sisäisesti yhtäpitävää tietojen vaihtoa. Kummallakin versiolla kaikki yhdeksän saivat paikallisen tuloksen COMPLETE_PENDING_REVIEW. Muutin tietoja ennen säilytyskuitin muodostamista. Yhtäkään suojattua kuittia ei murrettu. Ulkoisen vertailutiedon puuttuessa myös täysin kelvollinen toinen ajo näyttää samalta. Vienti pysyi lukittuna. Nykyinen tarkistus ei siten osoita, että aineisto kuuluu juuri varattuun yritykseen.

[Seuraava tehtävä](CLAUDE_NEXT.md) erottaa ennakkovarauksen, VM:n tunnistetun allokoinnin ja vastaanottajan myöhemmän kuitin. Varaus sisältää odotetut tunnisteet ja ikkunaviitteet. Todelliset ikkunatiivisteet syntyvät vasta havainnoinnin jälkeen. Lisäksi tarvitaan erillinen testi yhteyden avaajasta ja tapahtumantuottajasta. Nykyinen startup.py mallintaa vain yhtä vertaisroolia. Julkaisu- tai työluvan perusteeksi sitä ei saa käyttää.

## Toisto projektin juuresta

```bash
make review
make compare-history
make verify
PYTHONPATH=. python3 -B reviews/4846e9c/receiver_review_0884d58.py --lab
python3 -B -m lab.vm0.offline
PYTHONPATH=.:tests python3 -B reviews/w02-vm0a/count_mutations.py
PYTHONPATH=. python3 -B reviews/w02-vm0a/vm0a_review.py
```

Uuden portin komento on `PYTHONPATH=. python3 -B reviews/w02-vm0a/bound_checks.py`. Paluukoodi 2 tarkoittaa, että v2 puuttuu. Tämä on nykyinen tila. V2:ssa koodi 1 merkitsee puutetta ja 0 vähimmäistestien läpäisyä. Portti on erillinen varsinaisista projektitesteistä. Myös `make preflight` pysähtyy odotetusti koodilla 2, syynä PIN_EMPTY.

Erillisen lähdetarkistuksen voi toistaa luotetulla paikallisella lähdepuulla komennolla `PYTHONPATH=. python3 -B reviews/w02-vm0a/source_check.py POLKU_LÄHDEPUUHUN`. Vertaa tulosta source.json-tiedostoon. Tarkistus käyttää vain paikallista lähdekoodia. Se ei myönnä julkaisulle eikä binaarille hyväksyntää. Lähteen kahdeksan tiedoston Git-objektit tarkistettiin erikseen kyseisen commitin puuta vasten.

## Työnjako

- **Claude** saa erillisen lähdekopion tästä korjaushaarasta ja kortin CLAUDE_NEXT.md. Tarkista yhdeksän vaihtoehtoista syötettä, kaksi hyväksyttävää varausta sekä puuttuvat ja ristiriitaiset kuitit. V2-portissa on 19 tapausta. Kaksi myönteistä kontrollia estää kaikki syötteet hylkäävän ratkaisun hyväksymisen.
- **Qwen** jatkaa alkuperäistä Q3-tehtävää omalla haarallaan 7f46ec0:n päällä. Älä siirrä tätä katselmointihaaraa sen alle. Merkitse luovutukseen, miten koe osoittaa yhteyden muodostajan, miten lähettävän prosessin elinaika sidotaan tähän näyttöön ja miten kahvan siirto rajataan kokeen ulkopuolelle tai erotetaan omaksi kontrolliksi. Pidä yhteiset tiedostot ennallaan.
- **Katselmoija** tarkistaa seuraavaksi Q3:n ja VM-0a v2:n omia kantojaan vasten, vasta sitten yhteisen kokeellisen haaran. VM-0a v2 ei yksin avaa vieraskonetta, ensimmäistä vaiheporttia, vientiä tai mallivastausta. Ennen oikeaa koetta tarvitaan vielä käynnistimen ja todellisen jakelun katselmus sekä erillinen päätös.

Vanha VM-0-asennuspaketti pysyy poissa käytöstä. V1:n mainitsema Gitin osittaisen kloonin automaattinen lähdetiedostojen nouto on erillinen verkkotoimi. Sitä ei voi päätellä ZIPistä eikä se kuulu seuraavaan offline-työhön. Valitut lähdeviitteet ja tiivisteet ovat valmiina tässä paketissa.
