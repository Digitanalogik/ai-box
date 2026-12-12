# AI Agent Sandbox · arkkitehtuuripäätös 0.3

**Päätetty 12.12.2026 ensimmäistä yhden omistajan PoC:ta varten.** Hyväksymme kolmannen ehdotuksen yhteisen tapahtumamallin, erilliset valvontalähteet ja viennin oletuskiellon. Vaikein oletus ratkaistaan ennen oikean agentin liittämistä.

Arkkitehtuurissa on neljä vastuualuetta. Ohjain myöntää rajatun tehtävän, työkuorma käyttää omia työkalujaan, mallivälittäjä huolehtii tiedonsiirrosta ja riippumaton valvonta sekä tarkastus ratkaisevat tuloksen käsittelyn. Rajapinnat, omistajat ja palautuminen löytyvät [toimintamallista](operations.md). [Koko suunnitteluketju](synthesis.md) ja [päätökset D1–D56](decisions.md) erottavat lähtöoletukset valituista ratkaisuista.

## Vastaukset neljään avoimeen kysymykseen

| Kysymys | Päätös | Miksi |
|---|---|---|
| Milloin välitön pysäytys? D6, D25, D44–D45, D47 | Varmennettu suojatun kohteen muutos tai kielletty kirjoitusoikeus, luvaton toteutunut etuoikeus, vahvistettu kielletty verkkoyhteys sekä kolmen eri korkean sääntöperheen korrelaatio 120 sekunnissa. | Vahinkoa osoittava havainto riittää yksin. Täsmällisesti tunnistettu, jo torjuttu metadataosoitteen yritys on high + HOLD. Onnistuminen pysäyttää välittömästi. |
| Ensimmäinen alusta? D1, D2, D4 | Paikallinen kiinteä koekappale toimii nyt. Ensimmäinen tavoiteympäristö on erillinen Linux-VM, jossa ajetaan sekä runc-vertailu että runsc:n näkyvyyskoe. Ensimmäinen epäluotettava agentti saa gVisorin vasta porttien jälkeen. | Havaitsemisriskiä ei voi siirtää vaiheeseen 5. Jos runsc ei riitä, seuraava valinta on erillinen vierasydin ja sille varmennettu valvonta. Automaattista pudotusta runc-tasolle ei ole. |
| Missä ihminen hyväksyy? D11, D20, D38 | Erikseen luotetussa tarkastuspalvelussa ennen ensimmäistä ulkoista siirtoa. PoC:ssa nimetty ihminen hyväksyy tai hylkää. Orkestroija saa ehdottaa ja jonottaa. | Valmistuminen, tekninen tarkastettavuus, hyväksyntä ja julkaisu ovat eri asioita. Turvallinen hylkäyspolku tarvitaan alusta. |
| Mitä säilytetään? D9, D40 | Synteettisen PoC:n rajatut metatiedot 30 vrk. Transkripteja ei tallenneta. Tarkastusta odottava työtilakopio enintään 7 vrk ja sulkemisen jälkeen enintään 24 h, aikaisempi takaraja voittaa. | Vanhentunut ehdotus suljetaan eikä sitä vapauteta. Poikkeustapauksessa erillinen tapauskohtainen säilytyspäätös, omistaja ja tarkistuspäivä. Yrityspilotin tietoluokitus ja poistotesti tehdään ennen oikeaa aineistoa. |

Säilytysajat ovat tämän kokeen suunnittelupäätöksiä. Laboratorio tuhoaa keinotekoisen tiedostopuun heti. Paikalliset `out/`-tuloskopiot tarvitsevat erillisen elinkaarikäytännön. Automaattinen vanheneminen puuttuu tästä versiosta.

## Ajo ja tiedon kulku

```mermaid
flowchart TD
    C["Ohjain ja ajorekisteri"] --> I["Tarkistettu syöte"]
    I --> S["Kertakäyttöinen työtila"]
    C --> G["Mallivälittäjä ja käyttöoikeus"]
    S <-->|"Rajattu chat"| G
    G --> L["Hyväksytty paikallinen malli"]
    S --> F["Jäädytetty kopio"]
    F --> V["Erilliset testit ja muutostarkastus"]
    V --> R{"Vientipäätös"}
    R -->|"Valmis"| H{"Ihmisen tarkastus"}
    H -->|"Hyväksy"| X["Rajattu muutosehdotus"]
    H -->|"Hylkää"| D["Sulje ja poista"]
    R -->|"Epävarma"| Q["Vienti lukossa"]
    Q -->|"Vanhenee"| D
```

Kuvassa on tavoite. Ensimmäisessä laboratoriossa käytetään pelkkää staattista testiohjelmaa. Myöhemmin yksi tehtävä saa yhden puhtaan työtilan ja yhden mallikanavan. AIMO-Orchestrator voi toimia tilaajana. Työaseman tai työnantajan klusterin tunnuksia ei välitetä. AIMO voi olla myöhemmin erikseen hyväksytty mallipalvelu. Käytä henkilökohtaiseen kokeeseen synteettistä dataa erillään yrityksen aineistosta.

**Työn itsenäisyys.** Agentti saa luoda koodia, ajaa testejä ja toistaa korjauksia sovitun aikarajan ja budjetin sisällä. Uusi verkkokohde, tunnus, riippuvuus tai julkaisu vaatii uuden rajauksen. Ensimmäinen todellinen tehtävä on pieni Python-korjaus. TypeScript lisätään yhteensopivuuskokeena.

## Yksi tapahtumakieli, kaksi toimitusreittiä

```mermaid
flowchart TD
    A["Runtime ja verkko"] --> R["Todennettu vastaanotin"]
    G["Välittäjä ja vientitarkastaja"] --> R
    R --> P["Paikallinen sääntöpäätös"]
    R --> J["Kestävä tapahtumajono"]
    P -->|"Kriittinen"| E["Pysäytys ja oikeuksien sulku"]
    E --> K["Toimenpiteiden kuittaukset"]
    K --> J
    P -->|"Pidätys"| B["Vientilukko"]
    J --> D["Erillinen audit-säilö"]
    D --> S["SIEM ja tutkinta"]
    J --> M["Rajatut mittarit"]
    R -->|"Katkos tai hävikki"| B
```

Ennalta hyväksytty pysäytys käyttää samaa politiikkaa kuin myöhempi arvio. Se ei odota etäjärjestelmän vastausta. Kun kirjaus epäonnistuu, järjestelmä pitää viennin kiinni ja sulkee hostin uusilta töiltä. Jo tiedossa oleva kriittinen tapahtuma saa silti pysäytysetusijan. Paikallinen vartija sulkee myönnetyt oikeudet myös silloin, kun ohjaimen voimassaolopäivitys lakkaa.

1. Ohjain varaa ajon ja yritysnumeron sekä sitoo politiikan, tehtävän, syötteen ja kuvan tiivisteet. Uusi yritys saa uuden tunnisteen ja puhtaat taltiot. Korkeintaan yksi voimassa oleva suoritusvaltuus yritystä kohti.
2. Ennen työkuorman vapautusta ajonaikainen tunniste sidotaan lähteeseen. Kubernetesissa mukana ovat klusteri, solmun käynnistyskerta, Pod UID, container ID ja prosessin alkuaika. Antureita ei käynnistetä jälkikäteen. Alkuvaiheen epäselviä tapahtumia ei hävitetä.
3. Työkuorman stdout kulkee eri kanavassa. Vastaanotin tarkistaa vertaisidentiteetin sekä ajon ja lähteen sidoksen. JSON-kenttä `trust` kuvaa jo tehtyä tarkistusta. Se ei autentikoi lähettäjää. Paikallinen versio käyttää prosessin sisäisiä sidoksia.
4. Lähteellä on uniikki `source_epoch` jokaiselle istunnolle ja kasvava sekvenssi. Solmun nimi ei kelpaa aikakaudeksi. Avaimena on ajon, yrityksen, lähteen, aikakauden ja sekvenssin yhdistelmä. Täsmällinen kaksoiskappale ohitetaan. Ristiriita, aukko, vieras identiteetti tai puuttuva viimeinen tapahtuma estää viennin.
5. Kukin lähde kuittaa viimeisen sekvenssin ja pudotukset. Ohjain odottaa työn pysähtymistä, avoimien mallikutsujen täsmäytystä, tarkastajan tulosta ja kaikkien vaadittujen lähteiden kuittauksia. Viimeisen viestin katoamista ei voi havaita pelkästä sekvenssinumerosta. Siksi vaaditaan erillinen loppukuittaus ja odotusaikaraja.
6. Kun myös todistusaineisto on suojatussa säilössä, ohjain muodostaa tarkastusehdotuksen. Hyväksyntä sitoutuu lisäksi muutoksen, testituloksen ja havaintoaineiston tiivisteisiin. Muutos, vanhentuminen tai uusi hälytys mitätöi hyväksynnän. Vientipalvelu varaa käyttöoikeuden kerran, tarkistaa tietueen uudelleen ja luo korkeintaan yhden muutosehdotuksen.

## Mitä 250 millisekuntia tarkoittaa?

SLO-ehdotus on p99 alle 250 ms ensimmäisestä **luotetun vastaanottimen saamasta kriittisestä havainnosta paikalliseen oikeuksien estokuittaukseen**. Mittaa lisäksi lähdeviive, pysäytyskomennon toimitus, varmennettu prosessien loppuminen, verkon katkeaminen ja viimeisen mallipyynnön valmistuminen erikseen. Aikakatkaisu jättää tilan `PARTIAL` ja hälyttää. Ulkoisen hälytysjärjestelmän teknisen vastaanottokuittauksen tavoite on alle 30 s. Ihmisen käsittelylle ei luvata tätä vasteaikaa. Kumpaakaan palvelutasoa ei ole vielä mitattu.

**Automaattinen vaste.** Myönnä vain yritykseen sidottu oikeus pysäyttää kyseinen työ. Estä uudet mallikutsut ja vienti, peru aktiiviset virrat, sulje verkko ja pysäytä työ rinnakkain. Erota `REQUESTED`, `PARTIAL` ja `VERIFIED`. Kuollut prosessi voidaan todentaa päättyneeksi erikseen. Toistettu komento ei saa kohdistua seuraavaan samaa IP-osoitetta käyttävään työhön. Hälytys ei saa sisältää suoritettavaa komentoa.

**Vasteen virheherkkyys.** Yhdennetyn politiikan 16 lähtötunnisteen rinnalla on kuusi uutta sääntöä. AS-004, AS-005, AS-006 ja AS-014 kuvaavat eri vahvistettuja rajanylityksiä. AS-090 kertoo havaintokatkosta ja AS-091 epäselvästä kohteesta. AS-100 vaatii kolme eri high-sääntöperhettä saman yrityksen sisällä 120 sekunnissa. AS-090 sulkee työnjaon itsenäisesti. Näytön 30 sekunnin ryhmittely ei poista audit-tapahtumia. Käyttöliittymäryhmittely on vielä avoin.

## Tavoitealustan rajat

- **Verkko.** Ensimmäinen tuotetta muistuttava profiili sallii vain erillisen mallivälittäjän TLS-yhteyden. Käytä ohjaimen hallitsemaa sisäistä palveluosoitetta ja varmennettua palvelunimeä. Verkkoliikenne DNS:ään estetään erikseen. Oletusarvoisesti ei agentin yleisproxya. Lisää tarvittaessa erillinen, tunnistettu pakettipalvelu sekä ennalta hyväksytyt paketit. Tarkista IPv4, IPv6, UDP, TCP, solmu, metadata, muut ajot ja jo avoimet yhteydet. CONNECT ei takaa sisällön turvallisuutta.
- **Suoritus.** Erillinen testipooli, todettu runtime-käsittelijä, suojatut solmumerkinnät, taint, Pod Security Restricted, ei hostPathia tai hallintatunnuksia. Rajaa PID:t kubeletissa, levy tallennusratkaisussa, CPU ja muisti työkuormassa sekä enimmäiskesto ohjaimessa. Hyväksyntä tarkistaa lopullisen Podin. Datatason mallivalinta tarkistetaan välittäjässä.
- **Työtila.** Vain luku -juuri ja /input, syötteen oma versio, kiintiöity /workspace sekä erilliset rajatut tilapäisalueet. Tarkista noexec, nodev ja nosuid todellisista liitoksista. Työtilaan asennettu projektin .venv voi vaatia suoritusoikeuden. Tavallisen kehittäjän lähdekoodipuuta ei liitetä suoraan.
- **Julkaisu.** Julkaisupalvelu lukee pysäytetyn, muuttumattoman taltion. Rajaa tiedostomäärä ja koko, estä linkit ja erikoistiedostot, tarkista myös poistot, moodit, riippuvuudet ja automaattiset työnkulut. Lukuvirhe pysäyttää viennin. Eristä skannerit ja testit ilman tunnuksia. Ei suoraa yhdistämistä tai CI-ajoa julkaisusalaisuuksilla.
- **Rasituskokeet.** Mittaa 1, 4 ja 8 työtilaa yhden mallipaikan takana. Muuta rinnakkaisuutta vasta erillisenä kokeena. Seuraa viivettä, ensimmäistä tokenia, kustannusta hyväksyttyä muutosta kohti ja käsin käytettyä hyväksymisaikaa. Pidä esilämmitys pois, kunnes hyöty ylittää puhtaan alustuksen ja hallinnan kustannukset.

Tekninen lähdepohja ja alkuperäisten väitteiden korjaukset löytyvät [tarkistuksesta](verification.md). Toteutuksen tila on [backlogissa](backlog.md).
