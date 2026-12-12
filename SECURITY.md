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
| Vaarallinen muutos tuloksessa | Tuonnin, ajon, tarkastuksen ja viennin erottelu | Vain hyväksynnän muistimalli on toteutettu. |
| Verkon tai mallin kautta vuotava tieto | Etukäteen rajattu aineisto ja palvelukohtainen lupa | Syötteiden semanttista turvallisuutta ei voi päätellä pelkistä tunnisteosumista. |
| Vaarantunut luotettu solmu tai valvontapalvelu | Eri hallintaoikeudet, ulkoinen säilö ja ristiintarkistus | Täysin vaarantunut lähde voi jättää tapahtuman luomatta. Tämä koe ei todista sen eheyttä. |

## Tunnetut rajat

- Bubblewrap jakaa isäntäytimen. Laboratorion verkkoavaruus on yhteinen. Pieni seccomp-sallintalista estää uusien pistokkeiden ja prosessien luomisen. Ohjain antaa yhden valmiin paikallisen Unix-pistokeparin ilmoituskahvan siirtoon. Kokeessa ei ole internet- tai Kubernetes-verkkotestiä.
- Seccomp-ilmoitus välittää vain vakioidun ftruncate-kutsun. Valvoja vastaa aina EPERM. Mekanismi ei ole yleinen pääsynvalvontaratkaisu. Kiinteä tiedosto on jo valmiiksi luettavalla liitoksella. Ohjain ei lue ohjelman muistia eikä toteuta sen pyytämiä operaatioita.
- Inotify seuraa yhtä tunnettua tiedostoa. Se ei kata estettyjä avauksia, kaikkia kirjoitustapoja tai jokaisen tapahtuman lukumäärää. Puuttuva onnistumistieto ei todista kiellon onnistumista.
- Kahdessa positiivisessa kontrollissa vain synteettinen merkki liitetään tarkoituksella kirjoitettavaksi. Oikeaa isäntätiedostoa tai projektihakemistoa ei käytetä.
- Havaintojen paikalliset tulostiedostot ovat ylläpitäjän muutettavissa. Älä vie oikeita lokitietoja versionhallintaan. Tuotantokäyttö edellyttää itsenäisiä käyttöoikeuksia ja hävikin todennusta.
- Poikkeamahavainnot ilmoitetaan omistajalle yksityisesti. Liitä lähdeversio, vaaraton minimitapaus ja pelkistetty havainto. Jätä tunnukset, kehotteet ja asiakasaineistot pois.
