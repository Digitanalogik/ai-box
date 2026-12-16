# Miten koko keskustelu muutti suunnitelmaa?

**Keskusteluvienti 12.12.2026.** Aineisto sisältää kaksi erillistä PoC:ta, arkkitehtuurikuvien sanallista tulkintaa, välivertailuja, ohjelmatiedostoja ja lopullisen synteesin. Tämän version tärkein lisäys on yhteys päätöksestä sen hyväksymiskokeeseen. Eri lähteiden samanmielisyys ei vielä todista teknistä toimivuutta.

## Kolme kuvaa, yksi toteutus

Ensimmäisessä kuvauksessa näkyivät lähtöaineisto, muutostarkastus ja ihminen. B:n ensimmäinen kaavio nosti esiin politiikan, hälytykset ja orkestroinnin. PDF tarkensi työtilan elinkaarta. Kuvien tarkkaa syntyjärjestystä ei tarvita toteutukseen. [Arkkitehtuurin](../../architecture.md) ensimmäinen kaavio näyttää aineiston ja hyväksynnän kulun. Toisessa näkyvät paikallinen vaste ja auditointi. [Toimintamalli](operations.md) kertoo neljän vastuualueen valtuudet.

**Tarkastettu syöte tarkoittaa tunnettua versiota ja sallittua sisältörajausta.** Lähdekoodin, ohjetekstin ja asennusskriptien suorittaminen voi edelleen olla vaarallista. Samaa periaatetta sovelletaan agentin tuotokseen. Onnistunut muutos saa olla työtilassa, vaikka sitä ei koskaan hyväksyttäisi siirrettäväksi toiseen ympäristöön.

## Aineiston kattavuus

| Riviväli | Aineisto | Vaikutus projektiin |
|---|---|---|
| 1–199 | Ensimmäinen kaaviotulkinta ja seitsemän kysymystä | Neljä vastuualuetta, erotetut ohjaus-, tiedosto-, malli- ja valvontavirrat |
| 200–835 | A:n muistio kahteen kertaan ja aiemmat lähetysyritykset | Yksi lähde. Suoritusympäristön valinta, rajat ja mitattavat oletukset |
| 836–995 | A:n ensimmäinen tulkinta | D1–D12, erityisesti eristyksen ja näkyvyyden kytkentä |
| 996–1274 | B:n tiivistelmä, kaavio ja vertailu | D7:n muuttunut merkitys, D13–D17, paikallinen vaste ja GPU:n erottaminen |
| 1275–1405 | B:n kahdeksan sivun tulkinta | D18–D21, riippuvuudet, lopullisen Podin tarkastus, uusinta ja reititys |
| 1406–2080 | B:n dokumentit ja vastuunjako | D22–D24, oikean kerroksen todistus ja hälytyksen omistaja |
| 2081–2984 | B:n ohjelmat ja testit sekä arvio | D25–D27, erilliset koeprofiilit, toimituslupa ja valvontakatko |
| 2985–3462 | B:n käyttöönottoaineisto ja arvio | D28–D33, kiintiö, tallennus, Jobin uusinta ja manifestikokeet |
| 3463–6048 | A:n kerääjä, verkko, mallivälittäjä, ohjain, manifestit ja seitsemän ristiriitaa | D34–D45, kestävyys, mittarit, toimivalta ja todennettava toimeenpano |
| 6049–7227 | A:n agentti, kuvat, anturi, ohje ja B:n koetulokset sekä vertailu | D46–D56, viestit, onnistunut muutos, kattavuus ja rakennusketju |
| 7228–7841 | A:n rajapintatestit, mallijäljitelmä, raportointi ja ajoskripti | G01–G13, A1–A12 ja tulosten erittely [koematriisissa](validation.md) |
| 7842–8307 | Lopullinen suunnitelma | Neljä päätöstä, seitsemän vaihetta ja 48 alkuperäistä tehtävää [työjonossa](backlog.md) |

Vienti sisältää 8 307 riviä. A:n kaksi muistio-osuutta ovat keskenään samat. Erilliseen muistioon verrattuna keskustelutekstissä on lisäksi viittaus versioon 2 ja PoC 0.1:n ajatusten yhdistämiseen. Viittaus ei itsessään sisällä uuden version sisältöä. Yhteisten ajatusten syntyä toisistaan riippumatta ei oleteta.

Välilyönnit, rivinvaihdot ja vastaavat muotoiluerot sivuuttava vertailu löysi keskustelusta kaikki A:n 22 tuloshakemiston ulkopuolista tiedostoa ja B:n 19 ohjelma-, ohje-, määritys- ja havaintotiedostoa. Vertailu tunnistaa vastaavat aineistot. Se ei todista tavutason identtisyyttä eikä esimerkiksi Python-sisennysten vastaavuutta. Mittausten ensisijainen lähde on alkuperäinen aineisto. Gitissä säilytetään projektin kannalta olennaiset päätökset ja rajatut koetiedot. Alkuperäinen keskusteluvienti ja lähdeaineistojen raakalokit jätetään pois.

## Seitsemän toteutusristiriitaa

Ketjussa C-tunnuksia käytettiin kahdessa merkityksessä. Tässä taulukossa viitataan rivien 5872–5979 seitsemään toteutusristiriitaan.

| Aihe | Korjaus | Päätös ja työ |
|---|---|---|
| C1 · Mittarit | Poista ajotunniste mittareista. Yksittäinen ajo tunnistetaan auditista. | D34 · 5.8 |
| C2 · Polut | Käytä ratkaistua kohdetta, rajaa osumaksi vain oikea polkukomponentti ja pidätä epäselvä. | D35 · 1.5 |
| C3 · Kustannus | Erottele käytetty, varmasti käyttämätön ja epävarma varaus. Todenna loppukuitti kertaalleen. | D15, D36 · 3.3 |
| C4 · Eri anturit | Julkaise lähdekohtainen kattavuusmatriisi. Hylkää vaaditun ominaisuuden puuttuminen. | D37, D48, D49 · 1.3, 1.4 |
| C5 · Muutosten vienti | A:n riskiluokat ja B:n tiedostorajat yhdistetään muuttumattomalle kopiolle. Ihminen tarkastaa täsmälleen saman version. | D11, D26, D38 · 4.3, 4.7 |
| C6 · Kuljetus | Vaadi varmennettu vastaanotto, levylle säilyvä jono, ulkoinen kuitti ja hävikin käsittely. | D39, D54 · 1.6, 5.7 |
| C7 · Siivous | Säilytä vain tarvittava rajattu näyttö. Erota työympäristön poisto, tarkastuksen määräaika ja auditin vanheneminen. | D40 · 4.4, 5.10 |

## Missä keskustelun välipäätelmä muuttui?

- **D4.** Tiukan käynnistyksen suunnittelu oli perusteltua. Se ei ratkaise valvonnan katkeamista ajon aikana. Kumpikaan vanha koe ei osoittanut näkyvyyttä gVisorissa. Tarkista lähteet ja ehdot [teknisestä arviosta](verification.md).
- **D7 ja D29.** Riveillä 3377–3392 yksi sallittu kohde on vuoroin välittäjä ja yleisproxy. Ensimmäinen verkkoprofiili sallii yksinomaan mallivälittäjän. Pelkkä DNS-asetus ei sulje verkkoa.
- **D22.** A:n skenaarion 11 osumaa ja 13 rajapintatarkistusta eivät mittaa samaa asiaa. B:n onnistunut tiedoston luku ja numerovastauksen tarkistus koskivat tarkasti rajattua koeohjelmaa. Yleisen agentin kelpoisuus on auki.
- **D23 ja D43.** A:n kahdeksassa kohdeajossa sekä IP että liitosnimiavaruuden numero toistuivat. Aineiston tarkka numero poikkeaa ketjun esimerkkiluvusta. Kumpikaan ei ole identiteetti. Aseta sidonta ennen suoritusta, säilytä alkuperäinen järjestys ja luokittele myöhäinen epäselvä tapahtuma erikseen. Alustusvaiheen vertailulaskuri vaihteli profiileittain välillä 69–75. Luvusta 73 ei tehdä tunnistussääntöä.
- **D34 ja D50.** Ketjun varhainen oletus matalasta kardinaliteetista korjaantui kerääjän koodista. Ketjun nimitys B:n Falco-listasta on virheellinen. Lista on A:n 50-runtime-detection.yaml-tiedostossa. Eri profiileilla saa olla eri tarpeet, mutta profiilin todellisten liitosten ja sääntöjen on vastattava toisiaan.
- **D37 ja D48.** A:n kolmessa lähteessä on 17, 8 ja 3 lueteltua etuoikeuskutsua. Tämä ei ole prosenttimittaus turvan heikkenemisestä. Tetragon-luonnos rajaa Podit, mutta kyseisille kolmelle kutsulle ei ole samoja tapahtumakohtaisia suodattimia kuin avauskokeessa.
- **D45.** A:n havaintotilassa oli kolme karanteenin tilamittaria arvolla yksi ja nolla vastetapahtumaa. Toimeenpanotilassa vastetapahtumia oli kaksi. Tämän vuoksi sääntöosuma, suunniteltu toimi, annettu käsky ja varmennettu vaikutus on erotettava.
- **D46 ja D56.** Ensimmäinen A:n pyyntö ei vastaa B:n vaatimaa kenttäjoukkoa. Yhteistä rajaa testataan erikseen myös sisällölle, vastausrakenteelle ja työkalujen tilalle. Mallipyynnön tiiviste ei ole tuotoksen hyväksyntä.
- **D47.** Ehdotuksen lupaus pienestä anturimuutoksesta on liian optimistinen. Tällä versiolla nähdään yhden tunnetun testitiedoston muutos ulkopuolelta. Se ei osoita koko juuripuun kattavuutta.

## Lähdeviitteiden toistaminen

Lähde on `AI_Agent_Sandbox_Architecture_Synthesis.md`, SHA-256 `241f500634dc4099f2edf77647c0c53ac6de2a6cdb322b422ce07405b1299141`. Alkuperäisen viennin voi pitää repon ulkopuolella. Halutessasi tarkasta sen vastaavuus komennolla `python3 -B -m tools.traceability /polku/AI_Agent_Sandbox_Architecture_Synthesis.md`. Tarkistus lukee viennin datana, vertaa tiivistettä, päätösrivien tunnuksia, alkuperäisten tehtävien järjestystä, B:n testinimiä, A:n skenaariotunnuksia ja välittäjäkokeiden lukumäärää. Sisällölliset tulkinnat on arvioitu erikseen. Tavallinen testisarja toimii ilman keskusteluasiakirjaa.
