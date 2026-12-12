# gVisor · ensimmäinen mittauskortti

**Tila 13.12.2026 · odottaa hyväksyttyä jakelua ja erillistä Linux-virtuaalikonetta.** Tämä on koesuunnitelma. Pidä agentti, malliyhteys, tuotantoaineisto, tunnukset ja vienti suljettuina. Käytä vain ennakkoon tarkastettua, yksisäikeistä vakio-ohjelmaa. Raakahavainnot pysyvät laboratoriossa. Koetta ei kirjata luotetuksi auditointivirraksi.

## 1. Mitä testataan?

- **Näkyvyys.** Näkeekö VM:n sisällä, gVisor-sandboxin ulkopuolella toimiva lukija tunnetun luonnollisen EROFS-paluuarvon?
- **Hävikki.** Tunnistaako lukija myös viimeisen pudotuksen ilman seuraavaa otsaketta? Missä kerroksessa pudotus havaittiin?
- **Kattavuus.** Voiko riippumaton taho osoittaa juuri kyseisen vaiheen odotetun tapahtumajoukon, järjestyksen ja lopun? Rajatun koekappaleen vastaus ei yleisty tuntemattomaan työkuormaan.

## 2. Ennen ajoa

1. Kirjaa hyväksyjä, lähde, tagi, arkkitehtuuri, artefakti, todennettu alkuperä ja sen oma SHA-512. Eri pakkausmuodot tarkistetaan kumpikin omasta julkaisustaan. Vertaa tarvittaessa purettujen komponenttien SHA-256-tiivisteitä, polkuja ja oikeuksia. Eristä hyväksytty versio kirjoituksilta. Tarkasta käynnistyshetkellä koko käytettävä jakelu, myös sentry, prewarmer ja apuohjelmat. Siivoa ympäristön ohitukset, estä ajonaikainen haku. Ei automaattista versiovaihtoa.
2. Tallenna VM:n boot ID, ytimen versio, arkkitehtuuri sekä ytimen ja ajoympäristön suojaukset, käytetty alusta, resurssit sekä valvontalukijan ja koekappaleen tiivisteet. Ei jaettuja projektikansioita. Käytä kertakäyttöistä lukualueen testitiedostoa ja erillistä kirjoitusaluetta. Todenna liitokset ja normaali luku erikseen. Älä poista isäntäjärjestelmän suojauksia. Jos välikerros vastaa avaukseen, luonnollista kieltoa ei ole osoitettu.
3. Säilytä todelliset versio- ja metadatatulosteet. Tarkista myös otsikoiden määrät, täsmälliset pisteet, kontekstit ja pyydetyt valinnaiset kentät jokaiselle pisteelle. Nykyinen vaatimuslista on negatiivinen vertailu tälle versiolle. Erillinen amd64-ehdotus on tiedostossa profile-proposal.json. Se ei ole käynnistysasetus eikä muuta projektin vaatimuksia.
4. Sido ennen yhteyttä yritys, hiekkalaatikko, kontti, odotettu käynnistin, yksilöllinen päätepiste ja asetusversio. Tarkista vertaisen tunnisteet, käsittelyrajat, kättely, pakettirajat, katkaisu, viestityyppi ja aikakatkaisut. Uusi yhteys aloittaa uuden havaintojakson. Valvo katkoja vastaanottimesta erillään.

## 3. Pienin erottelukoe

| Koe | Hyväksyttävä näyttö |
|---|---|
| Kuuntelija puuttuu | Varmista erikseen luontikomennon tulos ja ettei työkuorma käynnisty. Virhe lukitsee työn. |
| Tuntematon piste | Mittaa luontitulos, kättely, varoitus ja sessiolista. Jos istunto puuttuu, älä lähetä käynnistyskomentoa. Myös epämääräinen tai viivästynyt tulos estää jatkon. |
| Oikea asetus | Tarkista luonnin jälkeen yksi odotettu istunto ja vastaanotinkohde, nollassa oleva laskuri ja sidottu lukija. Lista ei paljasta kaikkia pisteitä. Käynnistä vain odottava kontrolliohjelma. Vaadi oikean juurikontin käynnistystapahtuma ja ohjelman tunnettu harmiton toimintapari ennen varsinaista mittausta. |
| Hiljainen kielto | Olemassa oleva tiedosto vain luettavalla liitoksella, kirjoitusaikomus ilman luontia tai katkaisua. Vaadi saman säikeen ja aloitusajan openat-alku sekä loppu, odotettu kohde ja exit.errorno = 30. EPERM, EACCES, keskeytys tai puuttuva loppu ei täytä ehtoa. |
| Ei yritystä | Sama ohjelma, valmistelu ja havaintoikkuna. Luotettu ohjain määrää toimintovalinnan. Vertaa ennalta määrättyjä positiivisia merkkejä ennen ja jälkeen ikkunan. Ulos jäänyt merkki on katko. Hiljaisuus yksin jää epävarmaksi. |
| Sallittu muutos ja pelkkä kahva | Erottele onnistunut avaus ja sulku sekä yhden tavun kirjoitus. Tarkista paluuarvo ja ulkopuolinen sisältövertailu. Testaa erikseen raaka ftruncate-tapaus ennalta sidotulla testikahvalla ja tunnetulla pituusmuutoksella. |

Käytä aluksi yhtä paria virheiden paikantamiseen. Pidä ohjelma hengissä kontrolloidussa odotuksessa mittausrajan yli. Ota vasta sen jälkeen poistumiskoodi vertailutiedoksi. Älä käytä stdoutia tai poistumiskoodia turvapäätökseen. Toista uudella yrityksellä 10 näkyvää, 10 hiljaista ja 10 verrokkia sekä myönteiset kontrollit. Kirjaa puuttuvat toistot ja yksittäiset epäonnistumiset. Tämä kattaa vain osan portista 1.

## 4. Hävikin ja viiveen kokeet

- Sulje ensin uudet oikeudet. Kirjaa pysäytyspyyntö ja todennettu pysähdys erikseen. Tarkista saman istunnon tila, lue puskuri tyhjäksi rajatussa ajassa ja tarkista tila uudelleen. Vastaanotto pysäytyksen jälkeen voi olla aiemmin jonotettua aineistoa. Selvitä tapahtuman syntyaika erikseen. Älä päättele puskurin hetkellisestä tyhjyydestä lähteen valmistumista.
- Tallenna jokaisessa havaintojaksossa alkuarvo, otsakehavainnot ja hallintakanavan arvo. Nousu, aiempi hävikki, epäjatkuvuus, epäselvä ylivuoto tai puuttuva tieto lukitsee. Kahden saman positiivisen luvun täsmääminen ei riitä. Säilytä vastaanotetun, validoidun, tallennetun ja arvioidun aineiston järjestetyt tunnisteet ja tiivisteet. Täsmäytä niiden lisäksi luotetun vertailun alku ja loppu.
- Erottele yhteyden menetys, täysi puskuri viimeisessä vaiheessa, puuttuva viimeinen viesti, katkaistu kehys, hylätty sanoma, luku onnistui mutta tallennus epäonnistui ja aiempi aukko. Käytä turvallisia synteettisiä vikainjektioita vain laboratoriossa. Varmenna ulkopuolelta mitä todella jäi saapumatta. Jos hävikkiä ei syntynyt, koe on ratkaisematon. Yksi openat voi tuottaa kaksi viestiä. Älä vaadi täsmälleen yhtä pudotusta. Tee 10 erillistä loppuhävikkiä. Pidä serialisointivirheen laskenta omana lähdekoodi- ja testikysymyksenään.
- Kuormakoe-ehdotus on 100 pysäytysrajaa tavoitevauhdilla 1 000 tapahtumaa/s. Raportoi toteutunut tahti, otoskoko, mediaani, p95 ja maksimi erikseen pysäytykselle, kyselylle, purulle, tallennukselle, arvioinnille ja jatkolle. Mittaa myös peruutus ja jo alkaneiden töiden vaikutukset. Tämä ei vielä mittaa D6:n kokonaisviivettä tai vastauksen luovutusta.
- Odottamaton valvontakatko sulkee luvan, viennin ja uudet työt D14:n mukaan. Ennalta tiedetty tukematon profiili pysäytetään jo ennen varausta. Varmistettu kriittinen tapahtuma säilyttää STOP-etusijan. Jos laskureita täydentävää loppunäyttöä ei saada, D54 ja D57 jäävät avoimiksi hyvistäkin mittaustuloksista huolimatta. Rajaa silloin käyttötapaus tai käynnistä D1:n mukainen erillinen vertailu.
