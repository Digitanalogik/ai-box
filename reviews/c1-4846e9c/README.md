# AI Agent Sandbox · Clauden C1-katselmus

**13.12.2026 · Hyväksy C1 tutkimustuloksena. Pidä esikokeen muutos erillään Qwenin työstä.**

Suosittelen jatkamaan gVisor-koetta. Saapuneen kiellon voi osoittaa yhdellä hyvin kohdistetulla havaintoparilla. Väitettä siitä, ettei yritystä ollut, on paljon vaikeampi perustella. Se vaatii näyttöä myös valvonnan kattavuudesta ja havaintojakson päättymisestä. Ensimmäisen VM-kokeen kannattaa vastata näihin kysymyksiin erikseen.

**Päätös nyt.** Qwen jatkaa R13–R17-korjauksia ja vasta niiden välitarkistuksen jälkeen Q2/P5:tä. Claude saa Q1:n `d44ef6a` itsenäiseen C2-katselmukseen. Katselmointibundlea tai esikoepätsiä ei tuoda Qwenin työhakemistoon. Laboratorioon ei ole toimitettu hyväksyttyä jakelua tai VM:ää. Oikeaa runsc:tä ei ladattu, asennettu eikä ajettu. Gitin master, julkaisut, D1–D56, politiikka, skeema, hyväksyntäehdot ja työjonon tilat säilyvät.

## 1. Mitä saatiin toistettua?

ZIP on 34 835 tavua ja sen SHA-256 on `90ad06dd1294c05e42ad6b5c797d6cf485f95926760f4bdaddf561e0c7a864bf`. Kaikki viisi sisäistä tiivistettä täsmäsivät. Tarkistin muutoksen erillisissä klooneissa alkuperäistä `4846e9c`-pohjaa ja Qwenin uusinta toimitettua `d44ef6a`-versiota vasten. Testasin myös alkuperäisen Git-historian katselmointihaaraa. Pätsi kohdistui täsmälleen kolmeen tiedostoon (+379/−57). Ne ovat tools/runsc_preflight.py, tests/test_gvisor.py ja uusi tests/test_preflight.py.

| Havainto | Ennen pätsiä | Pätsin kanssa |
|---|---:|---:|
| Projektin omat testit, 4846e9c | 106/106 | 111/111 |
| Projektin omat testit, d44ef6a | 126/126 | 131/131 |
| C1:n ajettavissa olleet esikoetapaukset kummallakin pohjalla | 0/24 | 24/24 |
| Näiden tapausten käsittelemättömät poikkeukset | 6 | 0 |
| C1:n neljä funktiosopimusta | 2/4 | 4/4 |
| Identiteettiehdotuksen odotuksia vastaavat esimerkit | 13/13 | 13/13 |
| Jäädytetyt 106 testiä Q1-puussa | 106/106 | 103/106 |
| Jäädytetyt 126 testiä Q1-puussa | 126/126 | 123/126 |
| Aiemman Q1-portin epäonnistuvat ryhmät Linux-kokeineen | 0 | 1 · frozen-106 |
| R13–R17-lisäkokeet, kontrollit mukana | 2/11 | 2/11 |
| make preflight, projektin tyhjä versiolukitus | estetty | estetty · PIN_EMPTY |

**Rajoite.** Linux x86-64, Python 3.12.16, jsonschema 4.26.0, tavallinen käyttäjä. Tämän työtilan käyttöjärjestelmä kielsi testin oman AF_UNIX-pistokkeen luomisen jo valmistelussa (EPERM). Alkuperäinen C1-ohjelma palautti siksi pätsin jälkeenkin 1, tuloksena 28 onnistumista ja yksi ympäristövirhe 29 testistä. Myös alkuperäinen JSON-ajo keskeytyi tähän. Raportoin erikseen alkuperäisten 24 ajokelpoisen esikoetapauksen tulokset. Tulos, paluukoodi, komentokutsujen määrä, tiivistepoikkeamien määrä ja poikkeustyyppi täsmäsivät Clauden aineistoon jokaisessa näistä tapauksista. Erillisessä synteettisessä ENXIO-lukuvirheessä vanha koodi välitti poikkeuksen ja ehdokas palautti BINARY_UNREADABLE. Tämä ei ole puuttuvan pistokekokeen läpäisy. Clauden 25/25 jää hänen omaksi mittauksekseen.

**Mitä 0/24 tarkoittaa?** C1 vaatii uuden sopimuksen mukaisia tiloja ja virhekoodeja. Vanha järjestelmä saattoi turvallisesti keskeyttää työn ja silti hylkäytyä puuttuvan syykoodin takia. Kaikki runsc-vastaukset sekä komennon suoritus olivat testikaksoisia. Pätsin simuloitu onnistuminen perustuu testiin, joka muodostaa metadataa projektin omasta vaatimuslistasta. Se tuottaa myös ne kaksi nimeä, joita kyseinen gVisor-lähde ei määrittele.

**Linux-vertailu.** Kummallakin Q1-kierroksella ajettiin 33 Session-koetta ja 33 vastaanotinkoetta. Jälkimmäisissä tallentui kummallakin kierroksella 122/122 tapahtumaa, 33/33 sidosta, 20 välitettyä kieltoa, yksi muutos, 31 HOLD- ja 2 STOP-päätöstä. Uusia töitä hyväksyttiin 0. Kyseessä oli kiinteä bubblewrap-koe, johon sisältyy tunnettu havaintoaukko. Se ei osoita gVisorin EROFS-näkyvyyttä eikä pysäytyksen vaikutusta.

## 2. Integraatiopäätös

**Säilytä pätsistä** kaksoisavainten torjunta, tarkistetun tiedostokahvan käyttö, muuttuneen tiedoston jälkitarkistus, kaksirivisen version tunnistus, rajatut viestikatkelmat, virhekoodit, erillinen tallennusvirheen ilmoitus ja tilojen `metadata_verified` ja `runtime_verified` erottelu. Tiedostokahva auttaa polun vaihtuessa. Samasta tiedostosta voi silti tulla uusi sisältö, jos sitä saa kirjoittaa. Suojaa koko ajossa käytetty versio ja tarkista se uudelleen käynnistyshetkellä.

**Korjaa testisopimus vasta Q2-katselmuksen jälkeen.** Samat kolme testiä rikkoutuvat molemmissa jäädytetyissä sarjoissa. Ne eivät ole kuusi eri vikaa.

| Vanhan Pin-luokan testi | Selitys ja korvaava tarkistus |
|---|---|
| test_pass_records_full_result | Yksirivinen testisyöte hylätään. Käytä oikean muotoista kaksirivistä onnistumiskontrollia ja vaadi runtime_verified=false. |
| test_version_must_match_exactly | Virheellinen muoto pysäyttää ennen versiovertailua. Anna kelvollinen muoto väärällä tunnisteella ja tarkista VERSION_MISMATCH. Testaa muotovirhe erikseen. |
| test_metadata_gap_is_reported | Versio pysäyttää ennen metadatan tarkastusta. Käytä hyväksyttyä versiomuotoa ja erillisiä tyhjän sekä puutteellisen metadatan kokeita. Varmista toteutuneet komennot. |

Säilytä molemmat historialliset sarjat tuloksineen. Tee integraatiossa erikseen katselmoitu testisopimuksen muutos, jonka vertailu nimeää poistuvat oletukset ja uudet vastineet. Vaadi kaikkien muiden regressioiden läpäisy. Älä löysennä versiotarkistusta, poista testejä hiljaa tai muuta käynnissä olevan Q2:n välitarkistusta. Aiemman diagnostiikan seitsemän tapausta pysähtyivät pätsillä jo versioon. Sen paluukoodi 0 todistaa vain diagnostiikan suorittamisen.

**Täsmennys Clauden väitteeseen.** Vanha koodi vertasi koko siistittyä tulostetta. Pelkkä tagi ei täsmää. Kokeessa vanha funktio hyväksyi täsmälleen molemmat rivit sisältävän versiolukituksen, kun simuloitu metadata sisälsi kaikki pyydetyt pisteet. Ehdottomuus ”ei voi koskaan läpäistä” ei päde version vertailuun. Puuttuvat pisteet ovat silti itsenäinen este tällä julkaisulla.

### Lisäkokeet ja seuraavan muutoksen rajaus

| Havainto pätsin kanssa | Hyväksymisehto ennen luottamista |
|---|---|
| Otsikko väitti 999 pistettä, rivejä oli 8. Myös ylimääräinen tunnistamaton rivi hyväksyttiin erillisessä kokeessa. | Jäsennä molemmat osiot kokonaan. Vaadi täsmäävät määrät, yksikäsitteiset nimet, kentät ja tunnettu rakenne. |
| Kaikki fd_path-kentät sai poistaa ja silti metadata_verified oli tosi. | Johda pisteet, kontekstit ja valinnaiset kentät samasta arkkitehtuurikohtaisesta profiilista. Nykyinen vaatimuslista ei pyydä fd_path-kenttää. |
| Pelkkä versio ja runsc-tiiviste riittivät testimenestykseen ilman release_ref-arvoa. | Erota hyväksytty julkaisulähde, artefaktin tunnistus ja suoritettavan kokonaisuuden varmistus. Yksi lisämerkkijono ei todista alkuperää. |
| 9 000 merkin versioarvo hylättiin vertailussa, mutta tuotti vähintään 9 427 tavun tietueen ennen aikaleimaa ja tilaa. C1:n oma raja on 8 192 tavua. | Rajaa syötteet ennen käsittelyä, ulostulo jo luvun aikana ja sarjallistettu lopputulos tavuina. Tarkista myös required.json hallitussa virhepolussa. |
| Mallinnettu kohdetiedoston lukuvirhe nousi PermissionError-poikkeuksena sekä requirements- että launch-kutsusta. | Yhdistä käynnistyksen tarkistukset samaan tarkistimeen. Palauta hallittu esto, säilytä käynnistyskielto ja varmista, ettei varareittiä käytetä. Tätä tiedostoa ei ollut annettu Clauden muutettavaksi. |

## 3. Lähteestä tarkistetut gVisor-väitteet

Tarkistin [julkaisun](https://github.com/gvisor/gvisor/releases/tag/release-20261207.4) tagiobjektin `e05f70a68815492429b70c00deb5e22cce0c2cc3` ja [commitin 45c1d7d9](https://github.com/gvisor/gvisor/commit/45c1d7d9be43d6c6f93656c5abe3b507d6073f59) suoraan Gitistä. Alla olevat linkit osoittavat täsmälleen tähän versioon. Tarkistus ei vahvista ladattavan binäärin sisältöä, allekirjoitusta tai toimintaa.

| Väite | Arvio ja merkitys |
|---|---|
| Runsc tulostaa kaksi riviä. | [CLI](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/cli/cli.go#L109-L112) tulostaa version ja spec-rivin. [Metadatakomento](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/cmd/trace/metadata.go#L50-L70) ilmoittaa pisteiden ja vastaanotinkohteiden määrät. Tallenna aidon julkaisun tuloste ennen hyväksymistä. |
| ftruncate-pisteet puuttuvat. | **Vahvistettu amd64-lähteestä.** [Taulukko](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/seccheck/metadata_amd64.go#L23-L245) ja [raakapisteiden muodostus](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/seccheck/metadata.go#L221-L242) erottavat nimetyt ja numeroidut pisteet. [Kutsutaulukko](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/syscalls/linux/linux64.go#L112) sisältää itse järjestelmäkutsun. amd64 käyttää numeroa 77, [arm64 numeroa 46](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/syscalls/linux/linux64.go#L490). Raakaviesti sisältää [argumentit ja paluutiedot](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/kernel/task_syscall.go#L162-L184). Kahva pitää kohdistaa erikseen. |
| Kuuntelijan ja pisteen puuttuminen vaikuttavat eri tavalla. | [Luonti](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/sandbox/sandbox.go#L439-L452) suorittaa ensin [vastaanotinkohteiden valmistelun](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/boot/sentryapi/seccheck.go#L53-L57). [Yhteys ja kättely](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/seccheck/sinks/remote/remote.go#L80-L134) tapahtuvat jo siinä. Virhe keskeyttää oletuksena. Puuttuva piste hylätään myöhemmin [istunnon luonnissa](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/seccheck/config.go#L122-L162). [Käynnistys](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/boot/loader.go#L1041-L1045) kirjaa varoituksen ja jatkaa tätä polkua. Virhe yksin ei pakota käynnistystä keskeytymään. Todellista käynnistymistä ei mitattu. |
| Kättely ja istuntolista todistavat valvonnan. | **Eivät riitä.** [Hallintapalvelin](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/cmd/sentry/sentrycmd/boot.go#L833-L838) käynnistyy ennen käynnistyssignaalin odotusta. [Listaus](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/cmd/trace/list.go#L60-L82) kertoo istunnon, kohteen ja laskurin. Se ei erittele aktiivisia havaintopisteitä. [Juurikontin käynnistystapahtuma](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/boot/loader.go#L1688-L1706) on myöhempi erillinen kontrolli. Varmista ennen työkuormaa myös tunnettu toiminto. |
| Yhden runsc-tiedoston pinnaus riittää. | **Ei tällä käynnistyspolulla.** [Sentry ja esikäynnistin](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/sandbox/sandbox.go#L1266-L1295) valitaan erikseen. [Verkkoprofiili voi muuttaa sentry-valintaa](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/sandbox/sandbox.go#L3344-L3351). [Versiovertailun ympäristöasetus](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/gvisorbinaries/gvisorbinaries.go#L114-L141) voi vaikuttaa tarkistukseen. Hyväksy kokonainen muuttumaton jakelu. [Julkaisuohje](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/g3doc/user_guide/install.md#L197-L212) kuvaa eri jakelukanavat. Eri pakkausten omat tiivisteet tarkistetaan erikseen. |
| Otsake ei kerro lähteen viimeistä järjestysnumeroa. | [V1-otsakkeessa](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/seccheck/sinks/remote/wire/wire.go#L18-L47) on pituus, viestityyppi ja 32-bittinen pudotuslaskuri. [Viestien lähetys](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/seccheck/sinks/remote/remote.go#L194-L243) ei anna lähdekohtaista loppukuittausta. Myös hallintakyselyn 64-bittiseen kenttään muunnetaan saman 32-bittisen laskurin arvo. |
| Pysäytys poistaa kilpajuoksun. | [Pause](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/kernel/kernel.go#L1979-L1992) odottaa tehtävien ja käsitellyn asynkronisen I/O:n pysähtymistä. Ennen pysähtymistä työ voi edetä. Ulkopuoliseen palveluun jo hyväksyttyä toimintoa ei peruta tällä. Vastaanottimen puskuri ja pysyvä kuittaus pitää mitata erikseen. |

**Kohdepolun tulkinta.** [openat-toteutuksessa](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/syscalls/linux/points.go#L92-L119) fd_path liittyy lähtöhakemiston kahvaan. Onnistuneen avauksen uusi tiedostokahva tulee tuloksesta. [Viestikuvaus](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/seccheck/points/syscall.proto#L92-L158) erottaa nämä. Käytä saman yrityksen, lähdejakson, kontin, säikeen ja säikeen aloitusajan tietoja. Epäselvä pari tai kohde jää avoimeksi. Älä päättele tiedoston muuttuneen pelkästä avaamisesta. EROFS mittaa tässä valitun luonnollisen kiellon. EPERM ei yksin tunnista virheen aiheuttajaa.

## 4. Miksi nolla ei vielä ratkaise D54:ää?

**Uusi lähdekoodihavainto.** Jos [protobuf-muunnos epäonnistuu](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/seccheck/sinks/remote/remote.go#L209-L235), funktio palaa ennen laskurin kasvattamista. Laskuria kasvatetaan vasta lopullisen lähetysvirheen polulla. Tarkistin koodihaaran olemassaolon. Sen toteutumista tällä koekappaleella ei ole osoitettu. Lisäksi vastaanottimessa onnistuneen luvun jälkeen tapahtunut tallennusvirhe ei näy lähettäjän laskurissa. [Protokollan oma uhkamalli](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/seccheck/sinks/remote/README.md#security-considerations) pitää sentryltä tulevaa syötettä epäluotettavana.

Kokeilin 13 tilannetta pienessä loogisessa mallissa. Kolme ensimmäistä antavat tarkoituksella samat ulospäin näkyvät tiedot. Malli ei mittaa gVisoria, todennä hävikkien todennäköisyyttä eikä myönnä oikeuksia.

| Kokeen järjestäjän tietämä tilanne | Näkyvä aineisto | Johtopäätös |
|---|---|---|
| Ohjelma ei yrittänyt kirjoittaa | Käynnistys, laskurit 0 ja 0 | Vain vastaanotettu alkuosa tunnetaan. |
| Hypoteettinen virhe ennen lähetystä | Käynnistys, laskurit 0 ja 0 | Sama havainto. |
| Istunto on olemassa, pyydettyä pistettä ei käytetä | Käynnistys, laskurit 0 ja 0 | Sama havainto. Tämä on erillinen väärän profiilin esimerkki. |
| Viimeinen viestipari putosi | Otsake 0 ja hallintakanava 2 | Havaintoaukko. Yksi kutsu voi tuottaa kaksi viestiä. |
| Aiempi pudotus näkyy molemmissa | 1 ja 1 | Havaintoaukko säilyy lukujen yhtäsuuruudesta huolimatta. |
| Viesti luettiin mutta jäi tallentamatta | 0 ja 0, paikalliset kuitit eroavat | Havaintoaukko. |
| Kriittinen tieto varmistui ja muussa aineistossa on aukko | Varmennettu kriittinen tapahtuma | D47:n mukainen STOP_AND_QUARANTINE säilyy. |

**VM-kokeen tulkinta.** Pysäytys, laskurin luku ja puskurin tyhjennys voivat havaita viimeisen lähetyshävikin. Hyväkin tulos tukee vain mitattua mekanismia. Kymmenen havaittua pudotusta ja sata puhdasta pysäytystä eivät yksin täytä D54:n lähdekohtaista järjestys- ja loppukuittausvaatimusta. Vaadi samassa lähdejaksossa todennettu alku, pakolliset pisteet, katkeamaton seuranta ja ulkopuolelta todennettava loppu. Täsmäytä tunnisteet ja sisältö myös luku-, validointi-, säilytys- ja arviointivaiheessa. Pelkät kappalemäärät eivät erota puuttuvaa ja kaksinkertaista kuittausta.

**D57 pysyy ehdotuksena.** Sulje uudet oikeudet jo ennen odotusta. Sido mallivastauksen vapautus ja työkalun kertakäyttölupa erikseen yritykseen, vaiheeseen, sisältöön ja oikeuksien sukupolveen. Tarkista peruutus vielä käyttöhetkellä. Avoin raja pitää molemmat kiinni. D14 sulkee työnjaon valvontakatkossa. Varmennettu STOP säilyttää etusijan. Mallivälittäjä valvoo vain sen kautta kulkevia oikeuksia. Mittaa myös aiemmin käynnistettyjen töiden vaikutukset.

**Jos näyttö ei riitä**, vaihtoehtoja ovat lähteessä ennen hävikkiä annettava järjestysnumero, virhetili ja vahvistettu loppumerkki, tai suppeampi koe, jossa jokainen luvanvarainen toiminto kulkee ulkoisen toimeenpanijan kautta. Jälkimmäinen todistaa välitetyt luvat, ei kaikkia sisäisiä järjestelmäkutsuja. Vaarantuneen lähteen luotettavuus vaatii eri luottamusalueen näyttöä. Jos vaadittu näkyvyys ei onnistu, D1 ohjaa erilliseen Kata- tai tehtäväkohtaiseen VM-vertailuun. Kummankin havainnointi on osoitettava omalla kokeellaan.

## 5. Identiteetti ja rajattu työjono

Nykyinen v1-skeema hylkää standalone-gVisorin, jolla on pod_uid=null. Vastaava v1-tietue hyväksytään keksityllä merkkijonolla tai vaihtamalla runtime-arvoa. Se kertoo skeeman rajoista. Vastaanottimen todellista hyväksyntää väärällä sidoksella ei osoitettu. Älä keksi Pod-tunnistetta tai nimeä havaintoa simulaatioksi.

Hyväksy suunnaksi versioidut standalone-vm.v1- ja kubernetes.v1-profiilit. Kaikki 13 Clauden esimerkkiä käyttäytyivät odotetusti ehdotetussa v2-mallissa. Kolme lisätietuetta läpäisi myös skeeman. Niissä oli nollista koostuva Pod-tunniste, yksikonttisen VM-kokeen eri sandbox- ja juurikonttitunnisteet tai bwrap-lab yhdistettynä Kubernetes-profiiliin. Tämä on testattu muotosäännön tulos. Kahta eri konttitunnistetta ei pidä yleisesti kieltää monikonttisessa Podissa.

| Asia | Tiedon vahvistaja ennen normalisointia |
|---|---|
| Ajo, yritys, odotettu profiili, politiikka ja sovittu lähde | Luotetun ohjaimen ennakkorekisteri. Profiilia ei päätellä puuttuvasta Pod-tunnisteesta. |
| VM, käynnistyskerta ja sandbox | Isännän hallinta, käynnistystunniste ja ohjaimen varaama instanssi. Todenna tämän koekappaleen yksikonttisuus. |
| Kubernetesin Pod, solmu ja kontti | Tunnistettu klusteri, API-palvelimen antama Pod UID sekä solmun ja CRI:n vahvistama sidonta. Vastaanotetun merkkijonon muoto ei todista sidosta. |
| Yhteys ja havaintojakso | Vastaanotin tarkistaa yrityskohtaisen päätepisteen ja käynnistäjän. Uusi yhteys saa oman jaksonsa. Vastaanottimen järjestysnumero ei ole lähteen kuittaus. |

Ensimmäinen VM-koe käyttää rajattua raakadataa erillään auditointivirrasta. Säilytä v1 nykyisiä näytteitä varten. Ennen v2-käyttöä tarkasta skeeman lisäksi Binding, validoija, lähdekohtainen vertaisvarmennus, toistokäsittely sekä eri profiilien ristiinkokeet. Pidä havainto, päätös ja toimeenpanon kuitti erillään D56:n mukaan.

| Milloin | Vastuu ja seuraava toimitus | Pysäytysehto |
|---|---|---|
| Nyt | Qwen jatkaa sovitulla kehityshaaralla. Ensin R13–R17 ja 11/11 sekä koko välitarkistus. Sitten Q2/P5. | Yksi bundle, väliversion ja loppuversion tunnisteet. Alkuperäiset 106 ja 126 testiä säilyvät. P4 on avoin. |
| Nyt | Claude saa C2-paketin ja tekee itsenäiset, rajatut päätös- ja uudelleenkäynnistyskokeet Q1:lle ja tulevalle Q2:lle. | Q2:n puuttuva rajapinta näkyy PENDING-tilana. Ei toteutuskoodin muutoksia. |
| Rinnalla | Omistaja voi valmistella kertakäyttöisen VM:n ja hyväksyttävän jakelun. Esikokeen integraatio tehdään erillisellä haaralla, kun Q2 on katselmoitu. | 0.6 **estynyt**, kunnes aidon jakelun hyväksyntä ja vaadittu metadata on osoitettu. |
| Ensimmäinen VM | Mittaa alku, yksi kielto–verrokkipari, sallittu muutos ja loppuhävikki. Käytä erillistä mittauskorttia. | 1.2, 1.6 ja 1.8 pysyvät osittaisina. Portti 1 suljettu. Tehtävät 1.9 ja 1.10 sekä muut porttiehdot säilyvät. |

## 6. Toistaminen ja versionhallinta

Katselmointihaara `review/claude-c1-4846e9c` lisää vain hakemiston reviews/c1-4846e9c. Koodiehdokas `candidate/claude-c1-4846e9c` on erillisessä commitissa `25114ef52630d63b6738999a2ba5ef349741feab`. Molemmat perustuvat katselmointihaaran `e7dd1ce`-versioon, jonka sovelluskoodi vastaa Q1:tä. Ehdokkaan kolme tiedostoa täsmäsivät tavuittain Qwen-kloonissa kokeiltuun pätsiin. Alkuperäisen ZIP-pätsin SHA-256 on `60f067f316aa102f684be1c636bb7a34243a208e48b511bf9d249ace4cf894c1`. Bundlen oletushaara on edelleen master `7a8f654`. Qwenin paikallinen Git-historia on erillinen.

Ehdollinen toisto kahdessa uudessa katselmointikloonissa. Aja vain halutessasi tarkistaa tulokset. Qwenin työpuussa ei tehdä tätä varten mitään.

```bash
bundle=AI-Agent-Sandbox-review-C1.bundle
git clone --branch review/claude-c1-4846e9c "$bundle" c1-review
git clone --branch candidate/claude-c1-4846e9c "$bundle" c1-candidate
kit="$PWD/c1-review/reviews/c1-4846e9c"
(cd c1-review && make test && python3 -B "$kit/crosscheck.py")
(cd c1-candidate && make test && python3 -B "$kit/crosscheck.py")
python3 -B "$kit/boundary_model.py"
```

Alkuperäinen C1-ohjelma vaatii paikallisen Unix-pistokkeen luontioikeuden ja tavallisen käyttäjän. Viimeisen komennon odotettu paluukoodi tällä ehdokkaalla on 1. Aja komennot erikseen.

```bash
(cd c1-candidate && python3 -B "$kit/preflight_review.py")
(cd c1-candidate && python3 -B reviews/d44ef6a/run_review.py --lab)
```

crosscheck.py tulostaa diagnostiikan. Koodi 0 tarkoittaa raportin syntymistä. Tuloksia luetaan eritellyistä kentistä. Alkuperäinen C1-ohjelma on mukana muuttumattomana. source_check.py tarkistaa valitun gVisor-lähteen tekstejä paikallisesta Git-objektikannasta, jossa vaaditun tagin on oltava saatavilla. Se ei hae verkosta, käännä tai käynnistä gVisoria.

```bash
(cd c1-review && python3 -B "$kit/source_check.py" /polku/gvisor-lahdeklooniin)
```

Katselmointihakemiston results.json sisältää tulokset, tiedostotiivisteet ja koerajaukset. VM-CARD.md sisältää koejärjestyksen. CLAUDE_NEXT.md on C2-tehtävänanto. Erillinen C2-ZIP sisältää lisäksi Qwenin alkuperäisen lähdepuun ja tarvittavat vertailukokeet.
