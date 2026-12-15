# Turvallisuus ja käyttötarkoitus

## Luotettava alue

Laboratoriossa luotetaan käyttöjärjestelmään, kääntäjään, tähän tarkistettuun lähdeversioon, paikalliseen ylläpitäjään, ohjaimeen ja kiinteään testiohjelmaan. Ohjelman stdout ei vaikuta turvapäätökseen. Testin tiedostokahvan kohdistus perustuu kiinteään ohjelmaan sekä tuoreeseen juuripuuhun. Tämä ei ole tuntemattoman ohjelman ajopalvelu.

`make lab` ei hyväksy käyttäjän komentoa tai tiedostoa. Se kääntää tarkastetun koekappaleen, luo väliaikaisen tiedostopuun ja pysäyttää kokeen puuttuvaan tukeen. Se ei tarvitse pääkäyttäjää. Älä muuta järjestelmän suojauksia tai kytke järjestelmään käyttäjän lähdekoodia, tunnuksia tai oikeaa agenttia kokeen takia.

## Mitä uhkia käsitellään?

| Uhka | Ensisijainen raja | Jäljellä oleva riski |
|---|---|---|
| Epäluotettava ohje, riippuvuus tai agentti | Vähäiset oikeudet, rajattu kopio, erillinen runtime | Oikea agentti ja toimitusketjun tarkistukset puuttuvat. |
| Virheellinen luottamus lokiin | Oma lähdekanava ja sidottu yritys | Paikallinen ohjelmaraja ei autentikoi etälähdettä. |
| Kadonnut havainto tai viive | Puuttuva näyttö lukitsee tuloksen | Tuotantokelpoinen puskuri ja vahti puuttuvat. |
| Vaarallinen muutos tuloksessa | Tuonnin, ajon, tarkastuksen ja viennin erottelu | Hyväksyntäloki on pysyvä (`flock` + JSONL), mutta erillinen hyväksymispalvelu ja oikeuseriytys puuttuvat. |
| Verkon tai mallin kautta vuotava tieto | Etukäteen rajattu aineisto ja palvelukohtainen lupa | Syötteiden semanttista turvallisuutta ei voi päätellä pelkistä tunnisteosumista. |
| Vaarantunut luotettu solmu tai valvontapalvelu | Eri hallintaoikeudet, ulkoinen säilö ja ristiintarkistus | Täysin vaarantunut lähde voi jättää tapahtuman luomatta. Tämä koe ei todista sen eheyttä. |

## Tunnetut rajat

- Bubblewrap jakaa isäntäytimen. Laboratorion verkkoavaruus on yhteinen. Pieni seccomp-sallintalista estää uusien pistokkeiden ja prosessien luomisen. Ohjain antaa yhden valmiin paikallisen Unix-pistokeparin ilmoituskahvan siirtoon. Kokeessa ei ole internet- tai Kubernetes-verkkotestiä.
- Seccomp-ilmoitus välittää vain vakioidun ftruncate-kutsun. Valvoja vastaa aina EPERM. Mekanismi ei ole yleinen pääsynvalvontaratkaisu. Kiinteä tiedosto on jo valmiiksi luettavalla liitoksella. Ohjain ei lue ohjelman muistia eikä toteuta sen pyytämiä operaatioita.
- Inotify seuraa yhtä tunnettua tiedostoa. Se ei kata estettyjä avauksia, kaikkia kirjoitustapoja tai jokaisen tapahtuman lukumäärää. Puuttuva onnistumistieto ei todista kiellon onnistumista.
- Kahdessa positiivisessa kontrollissa vain synteettinen merkki liitetään tarkoituksella kirjoitettavaksi. Oikeaa isäntätiedostoa tai projektihakemistoa ei käytetä.
- Havaintojen paikalliset tulostiedostot ovat ylläpitäjän muutettavissa. Älä vie oikeita lokitietoja versionhallintaan. Tuotantokäyttö edellyttää itsenäisiä käyttöoikeuksia ja hävikin todennusta.
- Poikkeamahavainnot ilmoitetaan omistajalle yksityisesti. Liitä lähdeversio, vaaraton minimitapaus ja pelkistetty havainto. Jätä tunnukset, kehotteet ja asiakasaineistot pois.

## Yhdistetty laboratorio ja pysyvä tila

Käytä paikallisen vastaanottimen tallennukseen yksityistä, luotetun valvojan omistamaa uutta testihakemistoa. Sama valvoja hoitaa työnjaon, journaloinnin ja sulun sovitussa järjestyksessä. Tila ei tue epäluotettavan toimijan muokkaamia hakemistoja tai rinnakkaisia kirjoittajia. Prosessien ja tiedostojen omistajuus, ulkoinen eheysankkuri ja riippumaton kuittaus ovat erikseen todennettavia ehtoja.

`HostGate.open_state` lukee vain yhteisen kehitysversion v2-tilaa. V1-hakemisto, lokit ja vanhat varmuuskopiot on säilytettävä erillään muuttumattomina. Jos vanhalla isännällä on avoimia ajoja, sen työnjako pysyy estettynä, kunnes ylläpitäjä on täsmäyttänyt ne. Älä korjaa tilaa vaihtamalla versionumeroa, poistamalla omistajamerkkiä tai valitsemalla tyhjää hakemistoa. V2 ei tunnista vanhaa, rakenteeltaan ehjää tilaa ulkoisen vertailutiedon puuttuessa.

Aiempi VM-0-paketti voi pyytää vieraiden resurssien poistoa ja tulkita yhteysvirheen verkkokatkon onnistumiseksi. Älä käytä sen skriptejä isännällä tai vieraskoneessa. Tarkista [katselmus](docs/integration.md) ennen kokeen suunnittelua. Repon VM-0-osuus on offline-kokeilu.
