# AI Agent Sandbox · Q2, C1 ja VM-0 samassa päähaarassa

**Katselmus 13.12.2026 · W02 · päätös kehityskäytöstä**

Hyväksyn yhdistetyn version seuraavien laboratorio- ja ohjelmistokokeiden pohjaksi. **Alkuperäisen VM-0-paketin ajamista en hyväksy.** Komentokorvikkeilla pystyin toistamaan poistopyynnön resurssille, jonka luontia kyseinen ajo ei ollut varmistanut. Automaattiset käynnistys- ja siivouspolut jäivät pois päähaarasta. Yhteinen versio ei avaa oikean agentin ajoa, mallivastausten luovutusta tai artefaktien vientiä.

| Kehitysvirta | Mitä yhdistettiin | Mitä jäi avoimeksi |
|---|---|---|
| Qwenin Q1–Q2 | Paikallinen jono, havaintojen käsittely, yksittäinen kirjoittaja, isännän pysyvä työnjako ja palautus | Prosessien välinen todennus, ulkopuolinen valvoja, tilan ulkoinen vertailukohta |
| Clauden C1, Q2-katselmus ja VM-0 | Esitarkastus, korjauksen käyttökelpoiset osat, virhekokeet, rajattu koepohja ja sanomien tulkinta | Jakelun luotettava kiinnitys, aidot istunnot, turvallinen käynnistin ja hävikin mittaus |
| Riippumaton katselmus ja integraatio | Alkuperäinen Git-historia, tarkistusohjelmat, tallennus- ja päätösvirheiden lisäkorjaukset, VM-tulosten vastakokeet, yhteiset ehdot ja W02 | Yhdistetyn järjestelmän mittaus oikeassa eristysympäristössä ja erillinen toimeenpanon kuittaus |

## 1. Mihin tulos perustuu

Tarkistin Qwenin bundlen ja Git-objektit erikseen. Lähteen koko on 133 796 tavua, SHA-256 `1611b9c3de999743e74b7c86225fbd62da9e259aaff1d696ec02d38fe701b983`, HEAD `2e5c25846313ce8c47dc5628d35d1714f583b609` ja puu `bb04d14887e653786c1bd8c46e2385fb10c26313`. Syötteiden koot, tiivisteet ja alkuperäisten ajojen erittely löytyvät tiedostosta `reviews/2e5c258/results.json`. Mittaukset koskevat toimitettua historiaa. Käyttäjän paikalliset, commitoimattomat tiedostot eivät sisälly bundleen.

Päähaara jatkaa alkuperäisiä committeja `3014c5d` ja `7a8f654`. Qwenin ZIPistä uudelleen alustetun haaran työt on poimittu alkuperäisen historian päälle. Aiemmin siirretyt Q1-muutokset otettiin mukaan vain kerran. Q2:n lähteet `ae935ce, 43745b4, 4760291, 2e5c258` vastaavat tässä historiassa committeja `1292a8a, 1059173, 403fa09, 113e4f6`. Tarkistin sovitetun koodin ja testien sisällön ennen lisämuutoksia. Päärepon omat ohjeet, aputyökalut ja katselmukset säilyivät. Eri vanhempi tuottaa eri commit-tunnisteen.

Katselmoinnin lähtötila on `971f54d`. Muutos `3ccc936` yhdisti tallennuskorjaukset. `c7af1df` toi C1-ehdokkaan ja `d3f1c15` tiukensi sitä. `049da22` rajasi VM-kokeen, `fc7678b` lisäsi historiavertailun, `0b73d08` viimeisteli vastaanottimen virhepolut ja `d751179` tarkensi EROFS-näyttöä. Yhteisen version koneelliset mittaukset ovat tiedostossa `docs/results/integration.json`. Aikaisemmat tulokset ja työohjeet kuvaavat omia lähtöversioitaan.

### Lähtökoodin toisto

Kaikki seitsemän Qwen-committia läpäisivät oman aikansa testit erillisissä kopioissa. Testimäärät olivat järjestyksessä 113, 120, 126, 129, 136, 144 ja 147. Sain myös alkuperäisestä katselmointiketjusta käyttöön ohjelmat `q2_admission.py`, `run_review.py` ja `diagnostics.py`. Qwenin muuttamaton Q2 läpäisi `--q2 --lab` -ajon. Siinä olivat mukana 26 aiempaa tarkistusta, Q1-jatkokokeet 11/11, Q2:n pääsykokeet 6/6 sekä molemmat Linux-sarjat. P4 oli merkitty ohitetuksi. Clauden mainitsema puute koski toimituspaketin sisältöä.

| Tarkistus | Qwen 2e5c258 | Qwen ja Clauden luonnos | Yhteinen versio |
|---|---:|---:|---:|
| Version omat projektitestit | 147/147 | 147/147 | **177/177** |
| Clauden Q2-koettimet, läpi / hylätty / ohitettu | 4 / 8 / 1 | 8 / 4 / 1 | **12 / 0 / 1** |
| Kahdeksan täydentävää virhekoetta | 1/8 | 4/8 | **8/8** |
| N1, kriittinen havainto yhteisviassa | HOLD ja poikkeus | STOP | **STOP** |
| N2, portin tallennus ei onnistu suljettaessa | Poikkeus | STOP | **STOP** |

Vertailu koskee synteettisiä virheitä. Levyä ei täytetty. Paikallinen testiajo käytti tavallista käyttäjää. Nykyiset projektitestit ja määritellyt katselmointisarjat tuottivat samat tulokset yhdistelmillä Python 3.12.16 / jsonschema 4.26.0 ja Python 3.13.5 / jsonschema 4.19.2. Qwenin oman työaseman Python 3.14 -ajoa ei toistettu. Eri sarjojen tapausmäärissä on päällekkäisyyttä.

## 2. Vakavin havainto ja korjaus

Yhtäaikainen `fsync`-virhe tapahtumajonossa ja pääsynhallinnan tilatiedostossa paljasti aidon regression. Aiempi vastaanotin ehti merkitä havainnon tunnistetuksi. Virheen kirjaus kuitenkin keskeytti arvioinnin. Uusinta tallensi tietueen, mutta sääntömoottori ei enää käsitellyt sitä. Lokissa oli kaksi riviä ja arvioituja havaintoja yksi. Jäljelle jäi AS-090 ja HOLD. Kokeessa ei osoitettu luvatonta tuloksen luovutusta. Silti väärä päätös voi jättää työn käyntiin.

Yhteisessä versiossa lähde, yritys, aikakausi ja muoto tarkistetaan ensin. Kelvollinen havainto arvioidaan kerran ennen jonon kirjoitusta tai myöhäisen viestin aiheuttamaa hidasta tilapäivitystä. Kestävä kuittaus syntyy vasta onnistuneesta tallennuksesta. Uusinta korjaa vain puuttuvan tallennuksen. Se ei uusi sykettä eikä poista katkosta. Kriittinen muutos säilyttää AS-004:n ja katkos lisää AS-090:n. Väärä lähde ei saa pysäyttää väärää ajoa.

| Tunniste | Tulos ja rajaus |
|---|---|
| R01–R07 | Päätöksen etusija, aukon välitys, portin sitovuus, määräaika, kaksoiskappaleet ja järjestyksen tarkistus toistuvat. Aiempi määrittely on hakemistossa `reviews/0884d58`. |
| R08–R12, P1–P3 | Ristiriitainen tunniste, aiemmin altistunut rinnakkaisajo, pelkkä uudelleenluku, osittainen kirjoitus, tiedoston vaihtuminen ja yhden kirjoittajan sääntö on testattu. Vaurioituneen kokonaisen rivin jälkeinen aineisto säilyy. Katkennut lopputietue käsitellään erikseen. |
| R13–R17 | Tallennusuusinta, lukupaikan erottaminen kirjoituksesta, epäonnistunut palautus, vaurioituneen segmentin suojaaminen ja rivirajat ovat mukana. Alkuperäiset määrittelyt löytyvät hakemistoista `reviews/4846e9c` ja `reviews/d44ef6a`. |
| P5, N3, N5 | Pysyvä omistaja sulkee työnjaon keskeneräisestä ajosta ennen uutta työtä. Sama vanha loki sulkee myös muistinvaraisen mallin avauksessa. Aidon testiprosessin äkillinen lopetus vapautti lukon ja vanha työ jäi epäillyksi. Toinen omistaja torjuttiin. |
| N1, N2, N8, N9 | Clauden luonnos korjasi nämä neljä tapausta. Tallennusvirhe ei peitä STOPia, lyhyt kirjoitus käsitellään ja epäonnistunut pääsypyyntö perutaan muistissa. Tiedostoon voi jäädä edellinen näkymä, joten erillinen omistajamerkki on tärkeä. |
| N6, N7, N10 | Suljettua tilaa ei voi muuttaa. Ajon tunnistetta ei kierrätetä saman tilasukupolven sisällä. Tunnisteiden, jonon ja paikallisen terveyshistorian määrää on rajattu. Rajan jälkeenkin kelvollinen kriittinen havainto saa vaikuttaa päätökseen. |
| **P4 ja N4** | **Avoin.** P4 on ohitettu. N4 suorittaa palautuksen ja merkitsee puutteen ohitukseksi. Vanhan ehjän tilakopion kanssa mittasin `drained=False`, `affected=False` ja `new work admitted=True`. Tuloksia ei lasketa hyväksytyiksi. |

Clauden huomio tunnisteiden määrästä oli perusteltu. Qwenin tarkistetun Python-puun vastaanottimessa ja testeissä oli 21 eri katselmointitunnistetta (R01–R17, P1–P3 ja P5) ja 123 mainintaa. Tunnisteet jäljittyvät nyt samaan Git-puuhun. Katselmointitunnisteet eivät korvaa politiikan AS-tunnisteita.

**Luonnoksen jäljelle jättämät aukot.** Ylläpitäjän kuittaus ei saa avata porttia, jos `account` epäonnistui. Jos `resolve` vaihtoi tilatiedoston mutta hakemiston synkronointi epäonnistui, seuraava prosessi saattoi aiemmin hyväksyä uuden työn. Myös ristiriitainen tilannekuva ja lokin kohdistuksen epäonnistuminen testattiin. Uusi omistaja näkee kesken jääneen istunnon merkin ja sulkee työnjaon. Pelkkä tiedoston vaihto ja sen pysyvyys ovat eri ominaisuuksia. Katso [rename(2)](https://man7.org/linux/man-pages/man2/rename.2.html) ja [fsync(2)](https://man7.org/linux/man-pages/man2/fsync.2.html).

**Viisi lisäkoetta integraation päätteeksi.** Ennen korjausta kaksi päättyi poikkeukseen ja kolme väärään tulokseen. Nyt todennettu STOP palautuu loppuluennan virheestä huolimatta. Muu lukuvirhe sulkee portin ja välittää aiemman sopimuksen mukaisen poikkeuksen. Kirjoituspaikan hakuvirhe käsitellään tallennuskatkona. Myöhäinen havainto arvioidaan ennen portin levykirjausta. Myös aiemmin olemassa olevan lokin tavu- ja rivimäärä tarkistetaan. Moniselitteinen kokonainen tietue säilytetään ja sen segmentin kirjoittaminen estetään.

### Muuttunut tilamuoto

`host-state.json` on nyt **v2**. V1:tä ei migroida automaattisesti. Säilytä vanha tilahakemisto ja vanhat lokit. Selvittämätön isäntä pysyy suljettuna. Käytä uuden kehityskokeen synteettiselle isännälle omaa uutta yksityistä hakemistoa. Älä poista `owner.active`-merkkiä käsin. Omistaja olettaa luotetun hakemistopuun ja yhden paikallisen kirjoittajan.

Sukupolveen mahtuu 4 096 ajotunnistetta ja 4 096 ratkaisumerkintää. Vastaanotin säilyttää 64 uusinta terveysmerkintää ja pois jätettyjen lukumäärän. Tapahtumamuisti on rajattu jonon paikkamäärään lisättynä 32:lla. Rajat ovat PoC-valintoja. Niihin osuminen ei anna lupaa tyhjentää keskeneräisiä tietoja. Paikallinen omistajamerkki suojaa keskeytykseltä. Johdonmukaisen vanhan tilan tunnistus vaatii riippumattoman, palautusta kestävän vertailukohdan, esimerkiksi ulkoisen palvelun kuittaaman isäntäkohtaisen sukupolven ja lokitiivisteen. Pelkkä samaan varmuuskopioon kuuluva tiiviste ei riitä.

## 3. VM-0:n turvallisuus ja koetulosten merkitys

Tarkistin arkiston `vm0-kit-20261213.zip` ja sen sisäiset tiivisteet 44/44. Yhdeksän aiemman komentokorviketilanteen paluukoodit vastasivat odotuksia sovitetussa testikopiossa. Testiversiossa oli tilapäinen työhakemisto, KVM:n ja avainnipun saatavuutta kuvaavat testimerkit sekä asennuskorvike ilman omistajan vaihtoa. Seuraavat riippumattomat tarkistukset osoittavat, miksi yhdeksän odotettua paluukoodia ei vielä riitä.

| Havainto | Todiste ja päätös |
|---|---|
| Poistopyyntö ilman varmistettua omistusta | Multipass-korvike kirjasi epäonnistuneen luonnin jälkeen poistopyynnön samalle nimelle. Libvirt-polulla epäselvä ensimmäinen haku ja myöhempi onnistunut nimihaku johtivat pysäytys- ja levyjen poistopyyntöön, vaikka kokeessa ei luotu konetta. Todiste on `reviews/2e5c258/host-mocks.json`. Oikeita poistokomentoja ei suoritettu. |
| Verkkokatko pääteltiin hallintayhteyden virheestä | Molemmilla poluilla paluukoodi 255 tulkittiin onnistuneeksi katkoksi ja ajopyyntö lähti. DNS- tai TLS-virhekin voi estää yksittäisen tarkistuspyynnön. Tarvitaan toimiva vertailuyhteys ennen katkoa, terve hallintakanava sen jälkeen ja hypervisorin omat liitäntä- ja reittihavainnot. |
| Epäonnistuneen mittauksen aineisto vaarantuu | Keruu- tai siirtovirheen jälkeenkin siivous voi käynnistyä. Osittaisen aineiston talteenotto ei ole taattu. Vieraskoneen arkistoa ei saa purkaa automaattisesti isännällä. Pelkkä `--keep` ei korjaa käynnistyksen tai päätelmien muita virheitä. |
| Kiinnityksen ohitus siivouspolussa | Alkuperäisen `vm0.sh`:n riveillä 378–390 lopetuskäsittelijä rekisteröityy ennen tiivistetarkistusta. Virhepolku voi kutsua tarkistamatta jäänyttä suoritettavaa tiedostoa ja kohdistaa siivouksen kaikkiin kyseisen tilajuuren tunnisteisiin. Tätä havaintoa käsiteltiin lähdekoodista. |
| Liian heikko jakeluvertailu | Synteettisessä vertailussa pelkkä runsc kummassakin puussa riitti hyväksyntään. Myös epäsäännöllinen lisäkohde saattoi jäädä vertailusta pois. Tarvitaan etukäteen hyväksytty luettelo, tiedostolajit, oikeudet ja tiivisteet. |
| Näyttö voi sisältää salaisuuksia | Alkuperäinen aineisto säilytti synteettisen komentorivimerkin myös raakakehyksen base64-esityksessä, vaikka tulkitussa osassa oli tiiviste. Rajaa jaettavat tiedot sallittuihin kenttiin. Säilytä raakadata erillisessä valvotussa sijainnissa. |

**Poiston tarkka merkitys.** [Libvirtin virsh-ohje](https://libvirt.org/manpages/virsh.html#undefine) kuvaa kaikkien liitettyjen tallennustaltioiden poistopyynnön. [Multipassin delete-ohje](https://canonical.com/multipass/docs/latest/reference/command-line-interface/delete/) on versiokohtainen. Vanhasta kytkimestä ei voi päätellä, että juuri käyttäjän asennus toteuttaisi pyynnön. Jo väärään kohteeseen lähtevä pyyntö riittää estämään tämän paketin käytön. Myöskään isännän asetuksia muuttavaa valmistelua ei tarvita W02:ssa.

### Voiko analyysin hyväksyntään luottaa?

Alkuperäisen analyysin vastakokeet on talletettu tiedostoon `reviews/2e5c258/vm-evidence.json`. Ne on muodostettu synteettisesti, eikä niistä voi päätellä gVisorin todellista toimivuutta.

- Tyhjä hakemisto antoi 13 suorittamatonta osatarkistusta, paluukoodin 0 ja kehotuksen jatkaa VM-1:een. Sama jatko-ohje tuli simulaatiolle ja epäonnistuneelle esikokeelle.
- Puuttuva luonnin tulos tai väärä virheen syy sai hyväksynnän. Alkuperäisen ajon vaihe 6 käytti vaiheen 4 aineistoa. Pelkän vaiheen 6 pyytäminen ei tuottanut omaa mittausta.
- Kesken jäänyt avaus saattoi kelvata joutokäynniksi. Eri konttien sanomista muodostui pari. Kirjoituskahvan kontrolli hyväksyttiin ilman vastaavaa sulkua ja jälkitiivistettä.
- Laskuripari 7/7 sai luokituksen puhdas. Niin sai myös epäonnistunut toinen luku. Taustalukijan välissä vastaanottama kehys saattoi jäädä huomioimatta. Vaihe 11 meni läpi ilman kehystä tai osoitettua suoritusta. Vaihe 12 meni läpi sekä 100 tyhjällä että 100 loppuhävikkiä osoittavalla mittausrajalla.
- Istunnon synty ja kohdistus on varmistettava jo ennen testiohjelman käynnistystä. Pelkkä prosessin onnistunut luonti ja hiljainen kanava eivät riitä.

Päähaaran `lab/vm0/` sisältää rajatut OCI- ja istuntopohjat, pienen C-ohjelman, suppean sanomajäsentimen ja paikallisen tulkinnan. Ohjelma käännettiin varoitukset virheiksi muuttavilla asetuksilla. Sitä ei ajettu isännällä. Ohjelma pyytää kirjoituskahvaa erofs-tapauksessa. Se ei kirjoita tiedostoon. Molemmissa tapauksissa on havaintoikkunaa rajaavat lukuavaukset ja sulut. Käynnistyksen jälkeinen odotus on kokeellinen.

Uusi tulkinta erottaa havaitun kieltoparin (`EROFS_OBSERVED`), pelkät kontrollit (`IDLE_PATTERN_ONLY`) ja riittämättömän näytön (`INCONCLUSIVE`). Jos kokonainen avauspari häviää, tulos voi näyttää pelkiltä kontrolleilta. Siksi jopa havaintokuvion täsmätessä täydellisyys on `UNPROVEN` sekä `runtime_verified`, `advance` ja `release_enabled` epätosia. Kuusi offline-testiä kattaa tämän rajatun logiikan. Kattava elinkaari- ja keruutarkistus on Clauden seuraava työ.

**Mittaamatta jäivät** oikea KVM, libvirt, Multipass, gVisor, verkon katkaisu, käytännön viiveet sekä VM-0:n alkuperäinen 156 sekunnin simulaatio. Täällä ei ollut KVM-laitetta tai hyväksyttyä runsc-asennusta. Unix-tyyppisen SOCK_SEQPACKET-pistokkeen luonti palautti EPERM. Alkuperäisen selftestin, koko simulaation ja erillisen verkkosääntökokeen onnistumista en siten vahvista. Isännälle ei asennettu mitään. Automaattista valmistelua, verkkojen muuttamista tai VM-ajoa ei tehty.

## 4. Mitä gVisorista voitiin varmistaa

Tarkistin [julkaisun release-20261207.4](https://github.com/gvisor/gvisor/releases/tag/release-20261207.4) ja lähdecommitin `45c1d7d9be43d6c6f93656c5abe3b507d6073f59`. Lähdetarkistus ei hyväksy mitään ladattavaa binaaria.

| Kysymys | Johtopäätös |
|---|---|
| Voiko käynnistys onnistua ilman toivottua seurantaa? | [Lataajan virhepolku](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/boot/loader.go) voi kirjata alustuksen virheen varoituksena. Mittaa oikea versio. Vaadi ennen suoritusta täsmällinen terve istunto, kuuntelija ja oikea vastaanottaja. Molemmat virheitä sivuuttavat asetukset on suljettava. |
| Riittävätkö kaksi pudotuslaskuria? | [Remote-lähetin](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/seccheck/sinks/remote/remote.go#L194-L237) käyttää samaa laskuria tilaraportissa ja otsikossa. Sarjallistusvirhe voi palautua ennen laskurin päivitystä. [Otsikko](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/seccheck/sinks/remote/wire/wire.go) ei anna lähteen tapahtumakohtaista järjestysnumeroa ja loppukuittausta. Nollatkaan eivät yksin todista havaintojen täydellisyyttä. |
| Toimiiko ftruncate? | [Nimetyistä havaintopisteistä](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/seccheck/metadata_amd64.go) puuttuvat projektin vaatimat ftruncate-pisteet. VM-0:n 11 pisteen pohjalle löytyi staattinen vastine amd64- ja arm64-tauluista. Numeeriset truncate/ftruncate-parit ovat 76/77 ja 45/46. Raaka kutsunumero ei osoita tiedostokahvan kohdetta. Alkuperäinen C-ohjelma käytti truncatea. Kumpikaan kutsu ei kuulu pieneen havaintopariin. |
| Mikä paluuarvo osoittaa kiellon? | [Open-sanoman kuvaus](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/seccheck/points/syscall.proto#L99-L108) mainitsee −1:n. [VFS:n virhepolku](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/syscalls/linux/sys_file.go#L213-L219) palauttaa 0:n ja virheen erikseen. [Sentry](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/pkg/sentry/kernel/task_syscall.go#L190-L204) välittää molemmat. Synteettisessä kokeessa sallitaan vain nämä kaksi paluuarvoa ja vaaditaan errno 30. Mittaa oikea pari. |
| Riittääkö runsc-tiiviste kahdesta paikasta? | [GitHub-julkaisu peilaa alkuperäistä jakelua](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/.github/workflows/release_mirror.yml). Kaksi latauskanavaa ei muodosta kahta riippumatonta julkaisijaa. [Ajonaikainen valinta](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/sandbox/sandbox.go#L1269-L1305) edellyttää myös käytettyjen sentry- ja apubinaarien varmistusta. |
| Tarvitaanko sisäkkäinen KVM tai VirtualBox? | [gVisorin systrap](https://gvisor.dev/docs/architecture_guide/platforms/) sopii oletusalustana vieraskoneeseen ilman sisäkkäistä KVM:ää. Isännän Linux-KVM on eri asia. [Canonicalin ohje](https://canonical.com/multipass/docs/latest/explanation/driver/) vahvistaa QEMU-oletuksen Linuxissa ja macOS:ssä, HCS:n Windowsissa sekä VirtualBox-tuen poistumisen versiosta 1.18. Valinta ei vahvista ZIPin ajopolkuja. |

### C1-esitarkastus ja testisopimus

Komentorivi tarkistaa kiinnityksen, julkaisulähdeviitteen olemassaolon, avatun tiedoston tiivisteen ja kaksirivisen version. Se tarkistaa koko POINTS- ja SINKS-rakenteen, kappalemäärät ja pyydetyt kentät. Kaksoisavaimet, samannimiset pisteet, katkennut tuloste, puutteellinen profiili ja liian suuret syötteet estävät hyväksynnän. Tarkistus käyttää avattua tiedostokahvaa ja tarkistaa kohteen vielä komennon jälkeen. Valvojan on silti suojattava koko jakelu muokkaukselta.

Esitarkastuksen sisäinen `run_preflight` on metadata-apuri. Sitä voi kutsua pelkällä versiolla ja tiivisteellä. Ulkoisella CLI-polulla vaadittu `release_ref` on lähdeviite. Merkkijono ei todista alkuperää. `lab.gvisor.requirements` tarkistaa vain edellytyksiä ja `launch` kieltäytyy edelleen kaikesta käynnistyksestä. Vanhan diagnostiikan `Path.read_bytes`-korvike ei enää osu uuteen tiedostokahvalukuun. Siksi käytin sen lisäksi erillistä ENXIO-syötettä ja epäsäännöllisen tiedoston testiä. Tulos oli hallittu esto.

C1:n komentokokeista 24/24 tässä ajettavissa ollutta tapausta läpäisi tarkistuksen. Pistoketapaus jäi 25:ntenä ajamatta. Neljä lisäsopimusta ja 13 identiteettiesimerkkiä vastasivat odotuksia. Ehdotettu v2-identiteettiskeema hyväksyi myös neljä muodoltaan sallittua, mutta sitomattomaksi tai ristiriitaiseksi jäävää lisäesimerkkiä. Pelkkä rakenne ei tunnista lähettäjää. Nykyinen audit-v1 pysyy muuttumattomana. VM-tuloksia ei hyväksytä v1:een keksityllä Pod-tunnisteella. Pysyvän isäntätilan v2 on tästä erillinen tiedostomuoto.

## 5. Yhdistetyn version toistokoe

| Tarkistus | Tulos |
|---|---|
| `make review` | 177 projektitestiä ja 6 työpuutestiä läpi. Erillisissä katselmointisarjoissa 26/26, 12/12, 5/6 (P4 ohitettu), 11/11, 6/6, 12/13 (N4 ohitettu) ja 8/8. |
| `make verify` | Nykyiset projektitestit ja 33 kiinteän Linux-ohjelman Session-ajoa. 20 välitettyä kieltoa, 33 oikeaa sidosta, yksi tarkoituksellinen muutos. |
| Vastaanottimen Linux-sarja | 33 ajoa, 122/122 tapahtumaa tallessa, 33/33 oikeaa sidosta, 20 kieltoa, 1 muutos, 31 HOLD, 2 STOP, 33 työnjaon sulkua ja 0 uutta hyväksyttyä ajoa. |
| `make compare-history` | Kolmessa jäädytetyssä sarjassa 103/106, 123/126 ja 144/147 läpi. Kunkin vanhan sarjan paluuarvo on 1. Vertailu hyväksyy vain nimetyn, odotetun kolmen tapauksen eron. |
| `make preflight` | Odotettu esto `PIN_EMPTY`. Make palauttaa 2. Binaaria ei suoritettu. |

**Vanhojen testien täsmällinen ero.** Alkuperäisen Q2-toimituksen vanha katselmointiajo onnistui sellaisenaan. C1:n jälkeen sama historiallinen `run_review.py --q2 --lab` palauttaa 1. Vanhoissa 106 ja 126 testin ryhmissä on samat kolme poikkeamaa. Erikseen ajettu 147 testin ryhmä toistaa samat kolme. Niitä ei ole piilotettu tai muutettu historiassa.

| Vanha Pin-testi | Uusi sopimus |
|---|---|
| `test_pass_records_full_result` | Syötteen pitää vastata [kaksirivistä versiota](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/cli/cli.go#L110-L111) ja [kokonaista metadataa](https://github.com/gvisor/gvisor/blob/45c1d7d9be43d6c6f93656c5abe3b507d6073f59/runsc/cmd/trace/metadata.go). Ainoastaan metadata voidaan hyväksyä. |
| `test_version_must_match_exactly` | Muotovirhe ja oikein muotoiltu väärä versio testataan erikseen. Kumpikin pysäyttää ennen metadataa. |
| `test_metadata_gap_is_reported` | Käytä kelvollista versiota, jotta puuttuva piste todella tutkitaan. Tyhjä tuloste ja puuttuvat kentät testataan erikseen. |

**Mittausten tulkinta.** Kummassakin Linux-sarjassa on sama kuuden tapauksen jakauma. Nämä eivät ole 66 erilaista testiä. Välitetty kielto on kiinteän C-ohjelman ja seccomp-ilmoituksen koe. Suoraa luonnollista EROFS-paluuarvoa ei nähty ulkopuolelta tässä laboratoriossa. Tiedostokahvan myöntäminen ja todellinen muutos tuottavat erilliset pysäytyspäätökset. Kaikki sarjan ajot sisältävät tietoisesti merkityn havaintoaukon. Havainnon ja paikallisen päätöksen välinen enimmäisviive 2,835 ms koskee yhtä kirjattua otosta. Se ei ole prosessin pysäytysaika, lupaus 250 millisekunnista tai mittaus oikeasta gVisorista.

### Toistokomennot

Käytä täydellistä Git-kloonia tavallisena käyttäjänä. Katso ympäristövaatimukset projektin README-tiedostosta. Komennot voi ajaa erikseen projektin juuressa.

```bash
make review
make compare-history
make verify
PYTHONPATH=. python3 -B reviews/4846e9c/receiver_review_0884d58.py --lab
python3 -B reviews/2e5c258/n1_detail.py
python3 -B reviews/2e5c258/q2_review.py -v
python3 -B reviews/c1-4846e9c/crosscheck.py
make backlog
```

Historiallinen vertailu edellyttää Git-objekteja. Älä tulkitse C1-diagnostiikan paluuarvoa yksinään hyväksynnäksi. Myös alkuperäisen VM-paketin koettimien onnistuminen tarkoittaa vanhan ongelman toistumista. Pidä virhetulos ja sen odotettu toistuminen eri asioina.

## 6. Päätös seuraavasta kierroksesta

1. **Qwen tekee Q3:n.** Erillinen synteettinen lähettäjä, vastaanotin ja ulkopuolinen valvoja. Todellinen vertaisidentiteetti testataan myös väärällä, saman käyttäjätunnuksen prosessilla. Valvonnan katketessa uuden työn on jäätävä estetyksi. Mittaa päätös, ilmoitus ja kuittaus erikseen. Kortti on `docs/next/QWEN.md`.
2. **Claude tekee VM-0a:n.** Tee ilman oikeita isäntäkomentoja toistettava malli, joka pysähtyy epäselvään omistukseen, jakeluun, verkkotietoon tai puutteelliseen aineistoon. Palauta testit ja rajattu suunnitelma ensimmäisestä VM-parista. Kortti on `docs/next/CLAUDE.md`.
3. **Yhdessä arvioidaan seuraava askel.** Molemmat toimitukset katselmoidaan samasta lähtöcommitista. Ensimmäinen oikea koe on kiinteän ohjelman hiljainen kielto ja kontrolli hyväksytyssä kertakäyttöisessä vieraskoneessa. Valmistelun epäonnistuminen ei ratkaise runtime-valintaa. Terveeksi todennetussa mittauksessa toistuva puute ohjaa D1:n vertailuun. Kymmenen näkyvää, kymmenen hiljaista ja kymmenen vertailuajoa sekä hävikkikokeet tulevat vasta tämän jälkeen.

**Tilapäätös.** 0.6 on estynyt. 1.2, 1.6, 1.7 ja 1.8 ovat osittain toteutettuja. 0.7 ja 1.10 ovat avoimia. Vaiheportti 1 on kiinni. D57 on ehdotus mallivastauksen pidättämisestä. Sen hyväksyminen edellyttää lähteen loppurajan, kaikkien siihen kuuluvien havaintojen käsittelyn ja toimeenpanon mittaamista. Vastaanottimen itse lisäämä järjestysnumero tai tauko ei todista aikaisempaa häviöttömyyttä. Mittauksen epävarmuus pitää tuloksen ja mallivastauksen lukittuina.
