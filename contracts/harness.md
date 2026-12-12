# Mallivälittäjän sopimus

## Ensimmäinen PoC

`gateway/contract.py` tulkitsee ensimmäisen viestin tavujonon muistissa. Tällä versiolla ei ole verkkokuuntelijaa tai yhteyttä malliin. Tuotettava rajapinta on `POST /v1/chat/completions`. Korkeintaan 32 KiB pyyntö ja 16 KiB käyttäjätekstiä.

```json
{"model":"coder","messages":[{"role":"user","content":"Korjaa ensimmäinen testi."}],"max_tokens":1024}
```

- Mallin alias tulee politiikasta. Työkuorma ei valitse URL-osoitetta, reittiä, omistajaa, otsakkeita, valtuuksia tai ajotunnistetta. Tällä hetkellä sallitaan yksi tekstimuotoinen käyttäjäviesti.
- `max_tokens` on vapaaehtoinen, palvelimen määräämä yläraja on sitova. Puuttuva arvo saa oletusrajan 4 096. Asiakas voi pienentää sitä. Liian suuri arvo sekä nolla, totuusarvo, liukuluku ja tuntemattomat kentät hylätään.
- Valinnainen `tools` hyväksytään vain, jos se vastaa palvelimen hyväksyttyä työkaluluetteloa. Esimerkissä on yksi vaaraton `report_status`. Ensimmäisen kierroksen jälkeen tarvitaan erillinen tilakone, joka sitoo mallin kutsutunnisteen, argumenttiskeeman ja työkaluvastauksen. Työkaluja ei vielä suoriteta.
- Suoratoisto on pois. `stream` hylätään myös arvolla false. Myöhemmin välittäjä kokoaa kokonaiset työkalupyynnöt, validoi ne ja kirjaa päätöksen ennen niiden luovutusta. Mallin ehdotus ei todista agentin todellista toimintaa. Ulkoisen toiminnon suorittaa vain siihen valtuutettu palvelu.
- Estä tunnusten päätyminen syötteeseen, työkalutulosteisiin ja lokeihin. Oma virtuaaliavain on salaisuus. Suodata tiedot ennen historian muodostamista. DLP-osuma estää lähtevän pyynnön ja hälyttää. Eston onnistuminen mitataan vastaanottavan testipalvelun laskurista.

## Välittäjän toteutuspäätökset

1. Käytetään yhtä sisäistä, ennalta määrättyä mallireittiä. Vikatilassa työ jonotetaan tai lopetetaan. Ei pilvivarareittiä. MVP käyttää synteettisiä tehtäviä.
2. Lyhyt ajokohtainen oikeus sidotaan luotettuun työkuormaan, yritykseen, malliin ja aikaan ennen aktivointia. Ensimmäisellä Docker-kokeella oma oikeus ja yksityinen hallintakanava. Kubernetesissa rajatulle yleisölle projisoitu token, molempien päiden tunnistus ja TokenReview tai vastaava varmennus. Tarkista yleisö pyynnöstä ja vastauksesta sekä Pod UID. Tarkista ajon aktiivisuus myös tokenin eliniän sisällä.
3. Tarkista yhteisessä tapahtumassa `käytetty + varattu + uusi enimmäiskulu ≤ budjetti`. Laske koko mallikohtainen syöte, työkalumäärittelyt, mahdollinen lisäkulutus ja pakotettu vastauskatto. Jos luotettavaa ylärajaa ei saada, hylkää kovan budjetin työ. Pidä rahallinen ja tokenraja erillään.
4. `request_id` ja yritys muodostavat kertakäyttöisen avaimen. Tallenna varaus ennen lähetystä. Rajaa myös RPM, yhtäaikaisuus ja aika. Käytä samaa tilaa kaikilla replikoilla. Varmistetun loppukuitin perusteella käyttämätön osa vapautetaan kerran. Vahvistetusti lähettämätön kutsu voidaan purkaa. Epävarma kulutus jää pidätetyksi. Uusi laskutettava yritys tarvitsee uuden varauksen.
5. Peru kaikki oikeudet ja keskeytä virrat. Myöhäinen laskutus täsmäytetään aina. Suljetun ajon vastausta ei enää anneta agentille. Pidä vienti lukittuna epäselvässä tilanteessa.

Aiempi paikallinen 16 SQLite-yhteyden koe tukee varausten ideaa. Kahden replikan, peruuttamisen ja oikean mallin yhteiskäyttö on vielä vaiheessa 3.
