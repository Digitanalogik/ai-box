# Vastuut, valvonta ja palautuminen

Tämä on tavoitetilan toimintamalli yhdelle omistajalle, ei käyttöönottoväite. Eri roolit voidaan toteuttaa samassa lähdekoodipuussa. Hallinta- ja datatason käyttöoikeudet pidetään eri identiteeteillä, vaikka palveluita olisi vain muutama. Ensimmäinen toteutus on paikallinen ja verkkopalveluton.

## Neljä vastuualuetta

| Alue | Sallittu toiminta | Estetty toiminta |
|---|---|---|
| Ohjaus | Tilaaja, esimerkiksi aimo-orchestrator, tarjoaa tehtävän, projektiviitteen ja profiilin. Ohjain tarkistaa oikeudet, varaa yrityksen, hyväksyy tiivisteet ja hallitsee käynnistystä. | Tilaaja ei saa toimittaa vapaata PodSpeciä, vaihtaa mallireittiä tai myöntää julkaisulupaa. |
| Suoritus | Tavallinen UID, ei lisäkyvykkyyksiä, ei oikeuksien nostoa. Ajokohtaiset kopiot, työkalut ja riippumattomat resurssirajat. | Ei alustatunnuksia, projektin kloonausavainta, palveluntarjoajan tunnusta, hallintapistoketta, käyttäjän kotia tai GPU-laitetta. |
| Mallipalvelu | Erillinen palvelu. Ainoa työkuorman sallittu verkkoreitti myöhemmässä agenttiprofiilissa on mTLS-yhteys välittäjälle TCP-porttiin 8443. Välittäjän omat kohteet rajoitetaan erikseen. | Ei välittäjää saman Podin sivukontiksi. Ei suoria osoitteita, yleistä URL-hakua, mallin määräämää jatkoyhteyttä tai uudelleenohjausta. |
| Valvonta ja tarkastus | Ulkoinen vastaanotin todentaa lähteen. Erillinen tarkastaja valmistelee muutoksen. Nimetty ihminen hyväksyy sen erillisellä oikeudella. | Havainnolla ei ole komentovaltaa. Valvontatili ei voi julkaista. Testaaja ei voi muuttaa hyväksyttävää kopiota. |

[Samassa Podissa olevat kontit jakavat verkon](https://kubernetes.io/docs/concepts/workloads/pods/). Ensimmäisellä omistajalla voi olla yksi työkuormien nimiavaruus. Alustapalvelut ja niiden tunnukset sijoitetaan muualle. Eri nimiavaruudet eivät sellaisenaan rajaa liikennettä.

### Mitä tapahtuu oikeassa kehitystehtävässä?

1. Tilaaja pyytää pienen Python-korjauksen. Ohjain hyväksyy lähdeversion, tietoluokan, mallireitin, profiilin ja budjetin. Tuoja luo rajatun kopion ilman alkuperäistä .git-hakemistoa, tunnuksia tai kehittäjän paikallisasetuksia. Agentti voi käyttää puhdasta paikallista Git-historiaa.
2. Agentti saa iteroida omaa koodiaan ja testejään vapaasti sovituilla työkaluilla. Projektin .venv kuuluu työtilaan. Kehitystyökalujen väliaikaistiedostot ja kotihakemisto eivät jaa kirjoitettavia välimuisteja muiden töiden kanssa. Pythonin tavukoodit voidaan tuottaa kuvassa. Varmista, että rakennus todella onnistui.
3. Jos kokeeseen tarvitaan uusi riippuvuus, ohjain kirjaa tarpeen ja sulkee tai pidättää nykyisen työn. Erillinen rakentaja arvioi paketin ja sen asennusskriptit. Uusi hyväksytty kuva saa oman tiivisteen ja puhtaan yrityksen.
4. Valmistumisen jälkeen kaikki kirjoittajat pysäytetään. Tarkastaja lukee suljetun kopion, vertaa lähtöaineistoon ja ajaa luotetut testit eristetyssä ympäristössä. Agentti ei saa muuttaa hyväksymiskriteereihin kuuluvia vertailutestejä. Uutta testikoodia käsitellään epäluotettavana.
5. Jos ihmistarkastaja pyytää korjausta, aiempi ehdotus suljetaan. Uusi yritys saa tarpeellisen palautteen ja vain erikseen hyväksytyn välituloksen. Yritysten välissä ei siirry automaattisesti työtilaa, avaimia, lokia tai hyväksyntää. Hyväksyttykään muutos ei saa automaattisesti tuotantotunnuksia.

## Vasteet ja omistajuus

| Tilanne | Välitön päätös | Vastuu ja jatko |
|---|---|---|
| Odotettu testikielto | Testikanavalle yksi kohdistettu havainto. Ei julkaistavaa tulosta. | Alustaylläpito vahvistaa havaintopolun. |
| Suojatun kohteen kielto, epäselvä polku tai tarkasti tunnistettu torjuttu metadatapyyntö | HOLD. Tutki syy. Havaitsematon kohde käsitellään myös kattavuuspuutteena, jos ongelma voi koskea muita töitä. | Työn omistaja ja tarvittaessa ylläpito. Pelkkä link-local-alue ei yksilöi palvelua. |
| Puuttuva sidonta, loppukuitti, vastaanotto tai tallennus | HOLD ja työnjaon sulku epävarmalla suorituspaikalla. Korkean riskin työ keskeytetään. | Alustaylläpito selvittää puutteen aikavälin, vaikutusjoukon ja todentaa toipumisen. |
| AS-004, AS-005, AS-006 tai AS-014 | STOP_AND_QUARANTINE. Sulje myös saman epäillyn pohjan uudet työt tutkinnan ajaksi. | Alustaylläpito ja tietoturva tarkistavat kaikki osatoimet ja rajaavat vaikutuksen kuvaan, profiiliin tai solmuun. |
| AS-100 | Pysäytä vain sidottu yritys kolmen eri korkean sääntöperheen perusteella 120 sekunnissa. | Työn omistaja ja tietoturva arvioivat korrelaation. Sama hälytys toistettuna ei riitä. |
| Kielletty sisältö, DLP tai epäselvä laskutus | Estä välitys tai vienti jo ennen ulkoista vaikutusta. | Palvelun omistaja todentaa vastaanoton puuttumisen ja täsmäyttää kustannuksen. |

Poikkeavan pohjan työnjaon sulku on erillinen tavoitetoimi. Nykyinen paikallinen `drain_host` kertoo havaintokatkosta. Malli ei vielä toteuta kuvakohtaista työnjakoa. Toimenpide pyydetään sidotulle yritykselle vasta, kun valtuus ja kohde vastaavat ajorekisteriä. Kokeile samaa komentoa uudestaan ja vanhalle yritykselle. Vain oikea kohde saa muuttua.

## Mitä valvotaan?

- **Järjestelmäkutsut.** Lähtöinventaariona ovat A:n 17 kohdetta `unshare`, `setns`, `mount`, `pivot_root`, `chroot`, `ptrace`, `bpf`, `keyctl`, `add_key`, `perf_event_open`, `io_uring_setup`, `userfaultfd`, `process_vm_writev`, `open_tree`, `fsopen`, `move_mount` ja `mount_setattr`. Kirjaa kullekin ajotavalle saatavilla oleva lähde, tulos, erotus alustan alustukseen ja puuttuva näyttö. Tämä on testisuunnitelma. Ajoalustan omat toimet erotellaan identiteetillä ja vaiheella. Pelkkä kellonaika tai clone3:n ENOSYS-paluu ei riitä.
- **Tiedostot.** Arvioi open-, openat-, openat2- ja creat-kutsut, lyhyet ja osittaiset kirjoitukset, writev, pwrite64, truncate, ftruncate, linkit, rename molempine kohteineen, unlink, mkdir, chmod ja jaetun muistikuvauksen todellinen muutos. Tarkista tehokkaat liitokset myös /dev/shm:n ja muiden alustakohtaisten hakemistojen osalta. Työkalun ilmoitusta ei hyväksytä todisteeksi.
- **Verkko ja työkalut.** Todenna vastineet IPv4:lle, IPv6:lle, TCP:lle, UDP:lle ja paikallisille Unix-pistokkeille. Erottele AI-mallin ehdotus AS-050, erillinen lupa ja havaittu toteuma. Sallitun mallikanavan kautta voi vuotaa luettavissa olevaa tietoa. Siksi ensisijainen tietosuoja on syötteen minimointi ja reitin valinta tehtävän tietoluokalla.
- **Todisteiden elinkaari.** Salli vain tarkistetut kentät. Aseta erillinen kokoraja ja nopeusraja epäluotetuille lokeille. Älä anna niiden täyttää turvakanavan jonoa. Säilytä todistusaineisto erillisellä kirjoitusoikeudella ja varmista, ettei suoritusympäristön käyttäjä voi korjata tai poistaa jälkiä.

### Ensimmäiset mittarit

| Mittari | Rajatut tunnisteet | Käyttö |
|---|---|---|
| sandbox_protected_writes_total | runtime, outcome | Epääminen, oikeus, muutos ja epäselvä tapaus |
| sandbox_sensor_last_seen_timestamp_seconds | pool | Vertaa odotettuihin mittauskohteisiin, myös kokonaan kadonneeseen sarjaan. |
| sandbox_sensor_dropped_events_total | pool, stage | Erottele alkuperäinen hävikki ja myöhempi toimitusvirhe. |
| sandbox_runs_total | profile, result | Keskeneräiset työt, valvontakatkot ja toiminnalliset virheet eroteltuina |
| sandbox_model_requests_total | route, outcome | Hyväksytyt, estetyt, peruutetut ja epäselvät |
| sandbox_model_queue_duration_seconds | route | Paikan odotus erikseen käsittelyajasta. Ensimmäisen tokenin latenssi vasta luotettavasta mittauspisteestä. |
| sandbox_export_decisions_total | decision | Erota tarkastusvalmius hyväksynnästä ja toimituksesta. |
| sandbox_response_duration_seconds | stage, result | Lähdeviive, paikallinen kuitti, täydellinen eristys ja hälytyksen tekninen kuitti |

Pidä tunnistearvot suljettuina luetteloina. Tarkista, ettei ajomäärän kasvu kasvata sarjoja rajatta. Älä käytä ajotunnistetta, polkua, käyttäjää, IP:tä, raakaa URL:ia tai kehotetta. Raportoi hylätyt, ajamatta jääneet ja kesken jääneet työt. Kustannus hyväksyttyä muutosta kohti on kaikkien yritysten malli-, laskenta-, säilytys- ja tarkastuskustannus jaettuna hyväksytyillä muutoksilla. Jos hyväksyttyjä ei ole, ilmoita kokonaiskulu ja ettei suhdelukua voida laskea.

## Klusterikokeen rajat ja palautus

1. Käytä erillistä laboratorion solmupoolia ja tunnistettua ympäristöä. Tallenna lähtöasetukset ja kokeen omistamat resurssit. Vahvista oikea RuntimeClass-käsittelijä, Pod Security Restricted, solmun luotettu merkintä, taint ja luodun Podin lopullinen sisältö. Kokeile erikseen puuttuvaa käsittelijää ja ylimääräistä injektoitua komponenttia.
2. Aseta ensin neljän työn koekiintiö ja rajaa Jobien, tallennuksen, muistin ja suorittimien kokonaismäärä. [ResourceQuota](https://kubernetes.io/docs/concepts/policy/resource-quotas/) erottaa ei-päättyneet Podit ja oliomäärät. Neljän aktiivisen Podin raja ja kahdeksan Jobin raja eivät salli kahdeksaa samanaikaista yhden Podin ajoa. Testaa ylittävä jono ja erillinen suuremman kapasiteetin profiili. Mallipaikat hallitaan erikseen.
3. Säilytä tarvittava näyttö ennen siivousta. [Jobin TTL](https://kubernetes.io/docs/concepts/workloads/controllers/ttlafterfinished/) voi poistaa myös riippuvia resursseja. [emptyDir](https://kubernetes.io/docs/concepts/storage/volumes/) ei kestä Podin poistumista solmulta. B:n esimerkin 900 s ei määritä audit-aineiston säilytystä.
4. Katkossa sulje ensin uusi työnjako ja oikeudet. Tarkista aktiiviset työt, keskeneräiset mallipyynnöt ja vientijono. Pidä puutteellisen näytön tulokset lukossa. Palauta koesolmun asetukset ja poista ainoastaan kokeen omat resurssit. Varmista palautuminen näkyvällä, hiljaisella ja sallitulla vertailulla ennen uuden työn hyväksymistä.
