# W02 · Q3 ja VM-0a v2 · katselmus 13.12.2026

**Historiallinen katselmus.** [Uusin yhteenveto ja korjaukset](INTEGRATION.md) sekä [uusi työnjako](../../docs/next.md) korvaavat alla olevat jatkotehtävät.

**Yhteinen tarkastushaara on integration/w02-review.** Qwenin ja Clauden alkuperäiset toimitukset, katselmointikorjaukset ja yhteiset päätökset löytyvät samasta Git-historiasta. Master pysyy kohdassa `7f46ec0`. Ehdokas tarvitsee riippumattoman paikallisen IPC-uusinnan. Virtuaalikonetta, oikeaa agenttia, mallikutsua, uutta pinnausta tai vientiä ei hyväksytty. Kaikissa mittauksissa suojatun toiminnon vaikutus on toistaiseksi todentamatta.

Seuraavat työt ovat [Qwen Q3b](QWEN_NEXT.md) ja [Claude VM-0a v3](CLAUDE_NEXT.md). Työt voi aloittaa rinnakkain. Qwen käyttää yhteistä ehdokasta. Claude saa suppeamman lähdepuun `bebdd7f`, joka on sen esi-isä ja sisältää saman VM-koodin. Siten paikallisen prosessikokeen ympäristövaatimus ei siirry offline-mallin tehtäväksi.

## Tarkastetut toimitukset

| Aineisto | Tunniste ja tulos |
|---|---|
| Qwenin bundle | 408 042 tavua, SHA-256 `7340a9805e9bdbd1bb00249b5e5c02263cf8f861768abca4a7461f92a03cd961`. Täysi historia, yksi viite, kärki `4754c81ec8b777a883c90d5709378cbb95fb39b7`. Kolme committia yhteisestä kannasta, 16 uutta tiedostoa ja 5 919 riviä omalla alueella. |
| Clauden v2-ZIP | 29 060 tavua, SHA-256 `be84e6bfa6941035c426a98d95e3d596c551c2cc6f8ee5bff35829f1d6dc3baa`. Kannaksi merkitty `0e3cae71fb7c875bc7d8f00183b443f8f4f1c305`. Seitsemän uutta tiedostoa ja tarkistuslista. Tiedostojen tiivisteet täsmäsivät. Lisäykset tallennettiin sellaisinaan committiin `cff7ccd`. |
| Integraatio | Korjaamaton yhdistelmä `7000171`, VM-korjaukset `aba8fa4`, vertaiskokeen korjaukset `3d37daf`, yhteinen koodiversio `78ce637`. Haarat säilyttävät molemmat lähtölinjat. Työhakemiston aiempaa puhtautta tai toisen koneen raakahavaintoja ei voi todeta arkistosta. |
| Käyttäjän toimittama Q3-yhteenveto | Viestinä saatu JSON. Laskin neljän aikasarakkeen nimittäjät ja maksimit uudelleen 19 rivistä. En saanut alkuperäistä tiedostoa, yksittäisiä toistorivejä tai raakaa mittausketjua. [Tallennettu kooste](../../docs/results/w02-review.json) erottaa laskelmat omista kokeista. |

## Mikä estää Q3:n hyväksymisen

| Löydös alkuperäisessä toimituksessa | Tehty korjaus ja jäljellä oleva raja |
|---|---|
| **Q3.1 · Avoin työnjako omistajan kuoltua.** Tapauksen `owner_death_restart` odotusarvo sekä JSON näyttivät `open`. Ohjelma johdatti sen edeltävän vertaiskokeen sinetistä. Pysyvän tilan erilliskoe esti uuden työn kahdesti. | Erotin `admission_after_peer`, `owner_admission` ja lopullisen `admission`. Vain riittävä yhteisnäyttö voi avata työnjaon. Puuttuva tai epävarma omistaja sulkee sen. Omistajan kuoleman pitää tuottaa `closed` ja näkyvä aukko. Tässä ei havaittu luvatonta työn käynnistymistä. Omistaja käynnistyy yhä erillisenä kokeena vertaisajon jälkeen. |
| **Q3.2 · Kesto vaihtoi kohdetta.** Vastaanottimen puuttuva aika korvautui tuottajan 1 186 092 ns ajalla. Normaali EOF ja STOPPED saattoivat luoda STOP-ajan, vaikka pyyntöä ei ollut. | Vastaanottimelle lasketaan vain sen oma onnistuneen lähetyksen jälkeinen aikaväli. EOF ja vastapuolen ilmoitus eivät käynnistä mittausta. Kaikki lapset näkyvät omilla riveillään. Tavallisessa onnistumisessa vastaanottimen STOP-aika saa puuttua. |
| **Q3.3 · Tallennus ja kuittaus sekoittuivat.** Valvoja käytti tallennusilmoitusten lukumäärää kuittauksina. Tuottaja tarkisti vastauksen lajin. | Tapahtuman tunniste, järjestysnumero, rivitiiviste ja kertymä tarkistetaan. Tallennukset, kuittauksen onnistuneet lähetykset ja tuottajan ilmoittama vastaanotto erotetaan. Epäselvä kuittaus pitää työnjaon kiinni. Tuottaja on kiinteä testiprosessi, eikä sen oma väite riitä ulkoiseen todistukseen. |
| **Q3.4 · Ohjauskanavan sidonta.** Ohjauskanavan HELLO luotti ilmoitettuun PID:hen. Rekisteröintivastauksen tietoja ei sidottu varaukseen. | Vertaa paikallisen yhteyden tunnisteita pidettyyn lapsiprosessin kahvaan, rooliin ja kuljetukseen. Vaadi täsmäävä varaus ennen työluvan lähettämistä. Hylättyjen liitetiedostokahvojen vastaanottopää vapautetaan. Kokeen `real_ipc` on paikallinen johdonmukaisuustarkistus. Viestien alkuperän ja prosessin elinajan varmentaminen jatkuu. |
| **Q3.5 · Uusinta tuhosi vertailupohjan.** Ajaja poisti edellisen tapauksen kansion ja avasi tulostiedoston katkaisevasti. | Ensimmäinen ajo käyttää uutta `out/peer`-hakemistoa, uudet ajot luovat yksityisen `out/p-*`-hakemiston. Käytä ajajan tulostamaa polkua. Tiedoston luonti on yksinomainen. Säilytä keskeytyneet tulokset. Paikallinen levy ei ole ulkoinen eheysankkuri. |

Poikkeavan kehyksen lajille tehdään tyyppitarkistus. Lukituskiista erotetaan puuttuvasta tai vioittuneesta tilasta. Uusien testien lisäksi muutin olemassa olevien testien odotuksia tavoitellun käyttäytymisen mukaisiksi. Muutokset koskevat vanhojen tulosten säilyttämistä, tarkkoja tyyppejä, prosessien vähimmäisnäyttöä ja omistajan kuoleman jälkeistä sulkua. Alkuperäiset testit ovat vertailtavissa haarassa `w02/qwen-receiver`. Ympäristöä vaativia testejä ei poistettu eikä ohitettu.

## Mitä 19 riviä osoittavat

| Alkuperäisen JSONin kenttä | Arvoja | Maksimi ms | Ilman 1 500 ms taukoa, maksimi ms |
|---|---:|---:|---:|
| work_to_observation_ns | 12/19 | 2,931088 | 2,931088 |
| observation_to_decision_ns | 10/19 | 1 515,210339 | 10,454719 |
| decision_to_receipt_ns | 10/19 | 0,125451 | 0,082771 |
| stop_to_exit_ns, vanha laskenta | 19/19 | 1 523,853440 | 10,851703 |

Maksimit täsmäävät. Prosessirivejä on 39, niistä 38 sisältää ajan ja vastaanottimen kohdalla 18/19 sisältää luvun. Näistä ajoista ei voi jälkikäteen päätellä, milloin STOP-pyyntö todella lähetettiin. Neljä tapausta ilmoittaa avoimen työnjaon, kaikki 19 ilmoittavat viennin suljetuksi. Ytimen tunnistetieto on merkitty saaduksi 18 tapauksessa. Aikaleimapareja voi verrata 12 tapauksessa. Seitsemässä puuttuu alkuhavainto ja yhdeksässä lähetys sekä kaksi päätösaikaa. Kymmenen toiston osalta aineistossa on ainoastaan yhteenveto. Neljä toteutunutta sopimustarkistusta eivät kattaneet oikeaa omistajatilaa, pysäytyksen vaikutusta tai jokaisen kuittauksen alkuperää.

**Kaksi eri koetta ratkaisevat tulkinnan.** Tapauksessa `critical_storage_fault` tuottaja lähettää ensin aloituksen. Kriittinen havainto on järjestysnumerolla 2. Aiempi 1,753987 ms ja 0,082771 ms kuvaavat ensimmäistä esikatselua. Ajoin aidon paikallisen jonon ja päätöskoodin synteettisellä viestinvälityksellä. Esikatselujen järjestys oli HOLD, STOP, STOP. Vain viimeinen rivi tallentui. Molemmat viat kohdistuivat samaan jonoon. Tämä koe ei osoita kahden erillisen pysyvän säilön yhteisvikaa. Uusi yhteenveto erottaa ensimmäisen STOP-esikatselun, eikä yhdistele epäselviä toistoyrityksiä.

Tapauksessa `stop_during_storage_stall` vastaanotin nukkuu ennen todellista append-kutsua. Se vastaanottaa vain aloitusrivin. Valvoja päättää pysäytyksestä saatuaan viiveilmoituksen. Alkuperäinen koodi kopioi yhden ajan sekä ilmoitukselle että lähetykselle ennen lähetysyritystä. Käyttäjän JSON sisältää niistä vain ilmoituksen ajan. Vastaanotin lukee ohjauskanavaa tauon ja tallennuksen jälkeen. Tuottaja odottaa ensin kuittausta. Nämä havainnot eivät mittaa fsync-kutsun kestoa, oikeuksien sulkua eivätkä D6:n p99-vaatimusta.

**Päätös työstä 1.7.** Valvojan on voitava sulkea uuden työn myöntäminen ennen kuin vastaanotin palaa tallennuksesta. Käytetään erillistä synteettistä työntekijää, valvojan ohjaamaa koetaukoa ja riippumattomasti todennettavaa vaikutusta. Vastaanottimeen voi myöhemmin lisätä mittauskohdan. Yksi samassa säikeessä toimiva callback ei yksin ratkaise ongelmaa. Kadonnut kuitti jättää vaikutuksen tuntemattomaksi ja työnjaon kiinni.

## VM-0a v2

**Hyväksyn 11 rajattua syykoodia** offline-diagnostiikkaan. Tarkat nimet löytyvät [rekisteristä](../../lab/vm0/reasons.py). **Viisikenttäinen vm0a-ownership/1 saa kuvata järjestystä vain testissä.** FRESH kertoo tässä vain siitä, että tiedot täsmäävät testiaineistoon. Kirjattu `COLLECT` ei anna toteutuslupaa. Version 2 tehtävässä sidotaan yritys, valvojan ulkopuolelta todennettu havaitsija, viimeinen aineisto, omistuksen ja eristyksen uusintatarkistus, määräaika ja kertakäyttöinen haaste. Oikeus kulutetaan ennen yhtä pyyntöä. Kopiointikuitin on viitattava käytettyyn oikeuteen. Epäonnistuminen, vastauksen katoaminen tai epävarma omistus sallii vain paikallisen säilytyksen.

- **V2:n todellinen parannus** on erillinen varaus ja vastaanottokuitti. Yhdeksän sisäisesti johdonmukaista vaihtoa läpäisee edelleen paikallisen tarkistuksen. Kokonainen `assess` erottaa ne. Portissa kaksi täsmäävää tapausta pääsee tarkastukseen ja 17 estyy. Työkalua ei saa korvata kutsulla `lifecycle.validate`.
- **Uusi regressiotesti** ajoi kaikki 3 524 muunnosta myös `assess`-polkuun. Alussa 3 496 estyi ja 28 päätyi TypeError-poikkeukseen. Vaihetunniste aiheutti 20 ja väärä toimintolistan tyyppi 8 virhettä. Korjattuna 3 524 estyi ja kaksi erillistä ehjää kontrollia säilyi. Paikallisen lifecycle-testin eri tulos on odotettu, 3 504 estoa ja 20 keskeneräistä. Nämä tapaukset eivät kata kaikkia mahdollisia syötteitä.
- **Muita korjauksia** ovat kokonaislukujen tiukka käsittely, ylimääräisten ikkunoiden ja vanhan vireillä olevan syötteen torjunta, prosessien elinaikojen ja aikaleimojen tarkistus sekä yhteenvedon avainlista. Lopputarkistus ja vaiheportti pitävät oikean keräyksen pois käytöstä.
- **Lähteet.** Tarkistin [kahdeksan tiedoston otteen](../w02-vm0a/source.json) uudelleen paikallisesta gVisor-lähdepuusta. [Yhteyden alustus ja kahvan luovutus](../w02-vm0a/README.md) edeltävät varsinaista tapahtumavirtaa. Linuxin [unix(7)](https://man7.org/linux/man-pages/man7/unix.7.html) erottaa yhteyden tunnistetiedon viestin lähettäjästä. Kahdella nimettömällä pistokeparilla yhteyden tieto osoitti vanhempaan ja viestin tieto lapseen. Tämä on rajattu kontrolli. Todellinen sentry, lähettäjän vaihdos, jakelun aitous, eristyksen tila, luonnollinen EROFS ja viimeisen kehyksen puuttuminen jäävät avoimiksi. Tiedoston ja sen hakemistomerkinnän synkronoinnista kertoo [fsync(2)](https://man7.org/linux/man-pages/man2/fsync.2.html).

## Toistot ja hyväksymisraja

| Tarkastus | Tulos tässä työtilassa |
|---|---|
| Pohja / v1:n katselmointipohja / Claude v2 / korjattu Claude | 177 / 282 / 331 / 340 testiä hyväksytty. Korjatun haaran ZIP-kopiosta myös 340 ja erilliset sarjat. |
| Qwen omassa historiassaan | 245, 249 ja 287 löydettyä testiä peräkkäin. Viimeisessä 263 läpäisyä. Korjatussa haarassa 286/310. Suoraa IPC-ajoa ei voitu toistaa. |
| Kaksi toimitusta yhdessä | Ennen korjauksia 417/441. Korjausten jälkeen 449/473 sekä Python 3.12.16:lla että 3.13.5:llä. Samat 24 metodia jäivät läpäisemättä. Erillisten metodien määrä eroaa alitestien virheiden määrästä. |
| Ympäristö | AF_UNIX-pistokkeen luonti polullista kuuntelijaa varten palauttaa EPERM. 11 suoraa EPERM-virhettä ja 36 estynyttä kyvykkyyskutsua. Kaksi testiä olettaa kuljetuksen olevan käytössä ja kaksi odotusta epäonnistuu suoritusten puuttuessa. Yhteensä 49 virhettä ja kaksi epäonnistumista. `make review` ja `make verify` pysähtyvät testivaiheessa, koodi 2. `python3 -B -m lab.peer` palauttaa 2. |
| Lisäsarjat erikseen | Makefilen kahdeksan muuta testikomentoa, 86 hyväksyttyä, kaksi dokumentoitua ohitusta P4 ja N4. `make compare-history` palauttaa 0, koska kolmen vanhan version kunkin kolme vanhentunutta pin-testiä vastaavat odotusta. Vanhojen sarjojen omat paluukoodit ovat 1. |
| Uudet kontrollit | 23 vertaiskoetta ja 9 VM-testiä ovat mukana projektin 473:ssa. Lisäksi 3 erillistä omistajakoetta ja 2 yhteenvetotestiä läpäistiin. Omistajan kolme tapausta käynnistivät 7 omaa lapsiprosessia. |
| Alkuperäiset Linux-kokeet erikseen | 33/33 sidosta, 20 välitettyä kieltoa, yksi sisällönmuutos. Vastaanottimessa 122/122 tapahtumaa, 31 HOLD, 2 STOP, 33 suljettua ja nolla uutta hyväksyntää. Pysäytyspäätös ei osoita toteutunutta eristystä. |
| Offline-portit | 26/26, 19/19 ja 3 524/3 524. Esitarkastus estyy odotetusti koodilla PIN_EMPTY. Aitoa VM- tai runsc-ajoa ei suoritettu. |

Aja [Qwenin kortin](QWEN_NEXT.md) A-osa täydestä kloonista. VM-kokeet toistuvat [Clauden kortilla](CLAUDE_NEXT.md). Jos projektitestit pysähtyvät, `make lab` ja vastaanotinkoe voi ajaa erillisinä. Yksittäiset diagnoosit eivät muuta epäonnistuneen koontikomennon tulosta. Yhteenvetotarkistin on vain paikallinen ristiintarkistus. Se ei todista alkuperää eikä anna toimivaltaa.

**Päähaaran hyväksymisehto.** Vahvista yhteinen tulos, kaikki 19 tapausta ja 10 toistoa puhtaassa kloonissa paikallisilla Unix-pistokkeilla. Katselmoi jokainen poikkeama ennen yhdistämistä. Tehtävät 1.6–1.8 säilyvät osittaisina. P4/N4, D6, D54 ja D57-ehdotus tarvitsevat edelleen erillisen näytön. VM-vaiheesta päätetään vasta hyväksytyn jakelun, aloitus- ja eristysnäytön, omistusketjun ja erikseen katselmoidun ajajan perusteella.
