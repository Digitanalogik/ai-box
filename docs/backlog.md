# Toteutusjono ja hyväksymisportit

**Yhdistetty kehitysversio · 13.12.2026.** Työjonossa on 58 tehtävää. Alkuperäiset 48 tunnistetta säilyvät. Koko keskustelusta täsmennetyt 10 lisätehtävää on merkitty tähdellä ★. Vaiheita on seitsemän, koska numerointi alkaa nollasta. Koekoodia saa kehittää rinnakkain. Vaiheportti rajaa oikeiden työkuormien pääsyä seuraavaan ympäristöön.

**Työjakso W02.** [Uusi katselmus](../reviews/w02/README.md) yhdistää Q3:n ja VM-0a v2:n. [Työnjaossa](next.md) Qwen toistaa yhteisen IPC-kokeen ja mittaa erillisen työntekijän pysäytystä. Claude mallintaa kertakäyttöisen keräysoikeuden. Päähaara odottaa uusintaa. Vaiheportit säilyvät.

**Kohderuntimen hyväksymiskoe** etenee järjestyksessä 0.6 → 1.6 → 1.2 → 1.8. Ensimmäinen ratkaistava kohta on hiljaisen EROFS-paluuarvon vastaanottaminen valitulta runsc-versiolta. Jos se ei onnistu, päätös D1 käynnistää vierasydinvertailun ennen agentin tuontia.

Merkinnät *valmis* tarkoittavat tässä repossa todennettua rajattua tehtävää. *Osittain* tarkoittaa rajattua kokeilua. *Estynyt* vaatii mainitun ulkoisen kyvykkyyden. *Muutettu* kertoo korvaavasta työstä. *Myöhemmin* jää ensimmäisen profiilin ulkopuolelle. *Avoin* on toteuttamatta.

Tunnisteet viittaavat [päätösrekisteriin](decisions.md). Kontrollikohtaiset vastineet löytyvät [koematriisista](validation.md). Käytännön vastuut ja palautuminen on kuvattu [toimintamallissa](operations.md). Siirrä työ valmiiksi vasta, kun Git-muutokseen on liitetty rajattu testi tai toistettava havainto. Työn valmistuminen ei automaattisesti avaa vaiheporttia.

**Tärkeysjärjestys** on sidottu seuraaviin työjaksoihin. P0 tutkii ulkopuolista näyttöä ja päätöksiä. P1 rakentaa rajoitetun kehitystehtävän erillisessä VM:ssä. P2 todentaa toiminnan kohdeklusterissa ja kuormassa. P3 edellyttää mitattua käyttötarvetta. P2 ei tarkoita valinnaista ehtoa klusteriin vietävälle työlle.

## Vaihe 0 · Perusta

| ID | Tila | Työ | Hyväksymisehto tai näyttö | Prioriteetti | Päätökset |
|---|---|---|---|---|---|
| 0.1 | Valmis | Git, Makefile, CI-määritys | Tuore klooni läpäisee paikalliset sopimustestit. Etä-CI:n ajo jää tulevaan julkaisuun. | P0 | D32 |
| 0.2 | Valmis | Luotetun havainnon JSON Schema | Draft 2020-12, oikea ja virheellinen esimerkki testattu. Vieraat kentät hylätään. | P0 | D23, D56 |
| 0.3 | Valmis | Sama politiikka labran liitoksille, luokille ja kirjoituksille | Jokaiselle sallitulle alueelle syntyy oma testikirjoitus. Virheelliset alueet torjutaan. | P0 | D50 |
| 0.4 | Osittain | Sääntörekisteri ja sovittimet | 16 alkuperäistä ja kuusi uutta sääntöä. Tarvitaan myös lähdekohtainen todellinen näyttö kaikille vaadituille säännöille. | P0 | D37 |
| 0.5 | Osittain | Tavalliset kirjoittajat | Synteettiset kirjoitukset toimivat. Lisää compileall, Git, venv, pytest ja npm ilman oletusverkkoyhteyttä. | P0 | D51 |
| 0.6 | Estynyt | Kiinnitetyn runsc-version metatiedot | C1 tarkistaa rakenteen, kentät ja tiedostotiivisteen. Luotettu jakelulukitus ja runsc puuttuvat. Nimetty ftruncate puuttuu tutkitusta julkaisusta. Katselmoi koko jakelu ja arkkitehtuurikohtainen profiili ennen oikeaa koetta. | P0 | D1, D4 |
| 0.7 | Avoin | ★ Päätöksen ja toimeenpanokuitin tietosopimukset | Eri tunnisteet, perusteena tapahtumaviitteet ja politiikan tiiviste. Erota pyydetty, osittainen ja todennettu vaikutus. Raakatapahtuma ei voi käskeä toimeenpanijaa. | P0 | D56 |
| 0.8 | Valmis | ★ Päätösten, tehtävien ja kokeiden ristiintarkistus | Paikallinen testi tarkistaa kaikki 56 tunnistetta, kaksisuuntaiset tehtäväviitteet ja vertailukokeiden kattavuuden. | P0 | D22 |

**Portti 0 on auki toteutustyölle, suljettu työkuormille.** Toista testi Git-kloonista. Varmista valitun runtimen oikeat tapahtumapisteet sekä tietosopimukset. Uusi työ 0.7 kuuluu porttiin. Varmista ennen seuraavaa porttia myös versiokohtainen vastaussanoman tulos ja kyky havaita kadonnut vastaanotin.

## Vaihe 1 · Ulkoinen havainnointi

| ID | Tila | Työ | Hyväksymisehto tai näyttö | Prioriteetti | Päätökset |
|---|---|---|---|---|---|
| 1.1 | Valmis | Kiinteä Linux-koematriisi | Näkyvä, hiljainen ja vertailutapaus sekä kolme erityiskontrollia. `make lab`. | P0 | D10, D27, D28 |
| 1.2 | Osittain | Havaitse kielletty onnistuminen | AS-004 syntyy testitiedoston muutoksesta ja AS-005 kirjoituskahvasta. Yhteinen tallennusvirhe ei hävitä päätöstä. Kohderuntimen havainnot ja pysäytyskuitti puuttuvat. | P0 | D16, D47 |
| 1.3 | Avoin | Kattavuusmatriisi | Erottele avaus, kirjoitus, tiedostokahvan muutos, katkaisu, poisto, uudelleennimeäminen, muistikuvaus ja verkon molemmat osoiteperheet. Puuttuva kyky estää profiilin. | P0 | D4, D16, D37, D49 |
| 1.4 | Avoin | Etuoikeuksien tulkinta | Kartoita A:n 17 kutsua. Erota sallittu runtime-valmistelu, kielletty yritys ja todella myönnetty kielletty oikeus. | P0 | D27, D48 |
| 1.5 | Osittain | Todellisen kohteen luokitus | Testattu valmiiksi ratkaistu polku. Lisää liitos-, kahva-, linkki- ja prosessikohtainen kohdistus. Epäselvä jää avoimeksi. | P0 | D16, D35 |
| 1.6 | Osittain | Todennettu vastaanotin ja säilö | Q2 ja integraatio kattavat paikallisen jonon, uudelleenkäynnistyksen, tallennusvirheet ja epävarman isännän sulun. Q3 erottelee kuittaukset ja omistajan sulun. Toista Q3b:ssa 19 tapausta ja 10 toistoa. Yhdistä myöhemmin vastaanotin ja pysyvä omistaja samaan elinkaareen. P4/N4 vaatii ulkoisen ankkurin. Todellinen kuljetus ja riippumaton säilö puuttuvat. | P0 | D5, D14, D23, D39, D43, D54, D55 |
| 1.7 | Osittain | Päätös ja toimeenpano | Testattu päätöksen etusija myös lukuvirheessä. Mittaa erikseen havaitseminen, pysäytyspyynnön saapuminen, toimeenpano ja kuitti. Q3b mittaa erillisen työntekijän vaikutuskuittia ennen tallennustauon päättymistä. Pidä puuttuva kuitti tuntemattomana. | P0 | D6, D25, D44, D47, D56 |
| 1.8 | Osittain | Riippumaton havaintokoe | Välitetty kielto 20/20. VM-0a v2 sitoo synteettisen parin varaukseen. Tarkista v3:ssa kertakäyttöinen omistajuus, eristys ja kopiointikuitti. Todenna luonnollinen EROFS, vertailuajo, loppuhävikki ja vastaanottimen katkos vasta hyväksytyllä kohderuntimella. | P0 | D1, D4, D6, D13, D54 |
| 1.9 | Avoin | ★ Rajaa pysäytysoikeus ja kirjaa vastuut | Kokeile vanhentunutta yritystä, väärää kohdetta, osittaista sulkua ja ulkoista kuittausta. Hälytys ei anna SIEMille komentovaltaa. Testaa saman kuvaversion työnjaon lukitus. | P0 | D5, D6, D14, D44 |
| 1.10 | Avoin | ★ Havainto- ja toimeenpanotilan vertailu | Vertaa ennalta rajatulla kaksoiskokeella viivettä ja vastausten pidätystä eri malliviiveillä. D57 on ehdotus. Mittaa päätöksen jälkeen valmistuvat toimet. Puuttuva loppunäyttö pitää vastauksen lukittuna. | P0 | D6, D45 |

**Portti 1 on suljettu.** Vaadi 10 näkyvää ja 10 hiljaista luonnollista kieltoa oikeilla kohteilla ja yksilöllisillä havainnoilla. Kymmenen vertailua ja realistiset kirjoittajat ilman aiheettomia hälytyksiä. Varmista myönteinen kontrolli, anturikato, todellinen jonon täyttyminen, talletusvirhe ja uusien töiden esto. Tarkista erikseen paikallinen ja ulkoinen kuittaus. Toista kaikki ehdot myös hiljaisena. Varmista 1.9:n rajattu pysäytys ja 1.10:n vertailusarja.

## Vaihe 2 · Verkko

| ID | Tila | Työ | Hyväksymisehto tai näyttö | Prioriteetti | Päätökset |
|---|---|---|---|---|---|
| 2.1 | Muutettu | Riippuvuudet ennalta valmisteltuun kuvaan | Ensimmäinen profiili ei käytä yleistä CONNECT-välitystä. Erillinen pakettipalvelu vain tunnistettuun tarpeeseen. | P1 | D8, D18 |
| 2.2 | Avoin | Default deny molempiin suuntiin | Koekohteet osoittavat vieraan ajon, solmun, metadatan ja internetin sulkeutuvan. | P1 | D7, D29, D42 |
| 2.3 | Muutettu | Osoitteen kiinnitys ja erillinen DNS-esto | Yksi varmennettu palvelu. DNS:n TCP- ja UDP-yritykset havaitaan myös ilman connect-kutsua. | P1 | D29, D41 |
| 2.4 | Avoin | Minimoi työkaluvalikoima | Hyväksytty pakettiluettelo. Verkkoraja pitää myös työkalujen vaihtuessa. | P1 | D52 |
| 2.5 | Muutettu | Jaa A:n 13 testiä verkko- ja sovellusvaiheisiin | Koematriisi nimeää vastineet. Aja profiili molemminpuolisilla kontrolleilla. Varmista 2.7 ennen kieltojen tulkintaa. | P1 | D7, D22, D42 |
| 2.6 | Avoin | Rajaa A5–A8:n riskiluokat | Käytä omia testipalveluita. Todista kielto, havainto ja koekohteen nollavastaanotto. Siirrä kohteen todentaminen tarvittaessa erilliseen verkkokokeeseen. | P1 | D7, D13, D49 |
| 2.7 | Avoin | ★ Riippumattomat koekohteet ja laskurit | Hyväksytty positiivinen kontrolli ennen ja jälkeen koesarjan. Estetystä tapauksesta saadaan kerroksen kielto ja nolla vastaanottoa. Mittaa myös välittäjän oma ulosmenevä liikenne. | P1 | D8, D22, D41 |

**Portti 2.** Vain koeversio mallivälittäjästä vastaa. Myös palvelun nimenselvitys-, osoiteperhe-, solmu- ja häiriötapaukset testattu. Vaihe 3 käsittelee 13 vertailutestin loput kohdat. Poistetun proxyn tapauksessa testataan suljettu reitti eikä väitetä vanhaa 13/13-tulosta.

## Vaihe 3 · Mallivälittäjä

| ID | Tila | Työ | Hyväksymisehto tai näyttö | Prioriteetti | Päätökset |
|---|---|---|---|---|---|
| 3.1 | Avoin | Ajoon sidottu tunnistus, hallinta ja peruutus | Pyyntö hylätään ennen aktivointia ja sen jälkeen. Myös kesken oleva virta suljetaan. | P1 | D3, D21 |
| 3.2 | Osittain | Tiukka viestisopimus | Ensimmäinen tekstikutsu toimii tarkastimessa. Lisää työkaluvastausten sidonta ja aidot HTTP-rajat. | P1 | D3, D24, D46 |
| 3.3 | Muutettu | Jaettu varaus, täsmäytys ja RPM | Kaksi replikaa, rinnakkaisuus, aikakatkaisu ja toisto. Ei ylitystä. Epäselvä summa pysyy varattuna. | P1 | D15, D36 |
| 3.4 | Muutettu | Estävä DLP ja lokien tietojen minimointi | Hylkää myös oma avain. Vastaanottaja saa nolla kiellettyä viestiä. | P1 | D9 |
| 3.5 | Avoin | Nimetty paikallinen reitti | Vian aikana työ jää jonoon eikä siirry pilveen. | P1 | D21 |
| 3.6 | Myöhemmin | SSE ja vaihtoehtoinen API-muoto | Ensimmäinen profiili hylkää suoratoiston. Vaadi täydellisen työkalukutsun validointi ennen sen luovutusta. | P3 | D24, D46 |
| 3.7 | Avoin | Mallitapahtumat | Kerää vain hyväksytyt kentät. Testaa keinotekoisten salaisuuksien puuttuminen kaikista vastaanottimista. | P1 | D9, D13, D56 |
| 3.8 | Avoin | Yhteensopivuus | Koematriisi luokittelee 24 vanhaa testiä. Siirrä 10 välittäjätapausta ja niitä vastaavat A-kokeet uudelle palvelulle. | P1 | D3, D22, D24 |
| 3.9 | Avoin | ★ Mallin ehdotus, työkalun lupa ja toteuma | Kytke tapahtumat yhteen omilla tunnisteilla. Katkennut, tuntematon tai luvaton kutsu ei käynnistä työkalua. Tallenna sallittu päätös ennen välitystä ja tarkista se myös kuluttajassa. | P1 | D3, D21 |

**Portti 3.** Testaa tavoiterajapinta kahdella välittäjällä. Estetystä tapauksesta ei koidu ulkoista vaikutusta. Kaikki laskutettavat yritykset on täsmäytetty. Vanhalla tunnisteella ei saa uutta kutsua. Varmista myös työkaluluvan järjestys työssä 3.9.

## Vaihe 4 · Agentti ja vienti

| ID | Tila | Työ | Hyväksymisehto tai näyttö | Prioriteetti | Päätökset |
|---|---|---|---|---|---|
| 4.1 | Avoin | Toistettava peruskuva | Hyväksytyt lähteet, riippuvuuslukitus, SBOM, digest, allekirjoitus, alkuperä ja palautus. | P1 | D18, D28, D52, D53 |
| 4.2 | Avoin | Yksi hallittu harness ja oikea malli | Korjaa synteettinen tehtävä. Rajaa työkalut, polut, tuotokset, päivitykset ja laajennukset. | P1 | D10, D27 |
| 4.3 | Osittain | Muutostarkastus ja hyväksyntä | Muistimallissa hylkäys ja kertakäyttö toimivat. Toteuta pysyvä, riippumaton skannaus ja valtuutettu vienti. | P1 | D7, D11, D25, D26, D30, D38 |
| 4.4 | Avoin | Todisteiden elinkaari | Varmista tilannekuva ennen siivousta. Testaa vanhentuminen, poisto ja erikseen hyväksytty säilytys. | P1 | D9, D30, D40 |
| 4.5 | Muutettu | A1–A12 yksittäisinä kontrollikokeina | Tulosta matriisi estosta, havainnosta, kohdistuksesta, seurauksesta ja viennistä. Säilytä myös suorittamattomat rivit. | P1 | D22, D38, D45 |
| 4.6 | Avoin | Vaaraton kehitystehtävä | Riippumattomat testit läpäistään. Ei vääriä hälytyksiä, omavaltaista julkaisua tai tietojen sekoittumista. | P1 | D10, D51 |
| 4.7 | Avoin | ★ Hylkäyksestä uuteen yritykseen | Hyväksyntä, hylkäys, aikakatkaisu ja tuore poikkeama testattu. Vain erikseen hyväksytty välitulos ja rajattu palaute saavat ylittää yritysrajan. Uusi riippuvuus testataan erillisessä rakennusajossa. | P1 | D11, D18, D20 |
| 4.8 | Avoin | ★ Rajattu syötteen tuontipalvelu | Todenna versio ja sisältöluettelo. Erillinen purku torjuu linkit, väärät nimet, ylisuuret syötteet ja tunnukset. Agentti ei saa kloonaustunnusta eikä kirjoitusoikeutta alkuperäiseen. | P1 | D7, D12, D26 |

**Portti 4.** Aja erikseen skenaario ja jokainen kontrolli. Varmista läpimeno hyväksytylle muutokselle ja hylkäys kahdelle riskitiedostolle. Tuonnin rajat ja hylkäysketju on todennettu. Koko työn onnistunut aikainen pysäytys ei korvaa myöhempien kontrollien testejä.

## Vaihe 5 · Kubernetes

| ID | Tila | Työ | Hyväksymisehto tai näyttö | Prioriteetti | Päätökset |
|---|---|---|---|---|---|
| 5.1 | Avoin | Vie aiemmin testattu runsc-sovitin klusteriin | Kiinnitä runtime, protobuf-versio ja tiukat asetukset. Testaa valittu CRI. | P2 | D1, D4, D37 |
| 5.2 | Avoin | Puuttuva anturi estää aloituksen | Ei työprosessia ilman vaadittua kuuntelijaa, kenttää, tapahtumapistettä tai lähdesidosta. | P2 | D4, D14 |
| 5.3 | Avoin | Sidonta todelliseen työkuormaan | Klusteri, solmu, Pod UID, container ID, alkuaika ja yritys. Simuloi uudelleenkäyttö. | P2 | D23, D33, D43, D55 |
| 5.4 | Avoin | Eristetty pooli | Vahvista RuntimeClass-käsittelijä, suojatut labelit, taint, Node authorizer ja NodeRestriction. | P2 | D2, D17, D19 |
| 5.5 | Avoin | Lopullisen Podin tarkistus | Väärä kuva, oikeus, liitos, verkkotapa tai runtime hylätään. Malli tarkistetaan välittäjässä. | P2 | D19, D32, D44, D53 |
| 5.6 | Avoin | PID- ja resurssirajat | Todenna kubeletin ja cgroupin laskurit, levyrajat ja eviktio. | P2 | D27, D30, D31 |
| 5.7 | Avoin | Keräys ja ulkoinen toimitus | Pysyvä jono, uudelleenyritykset, levy- ja verkkohäiriöt, ulkopuolinen kuittaus. | P2 | D5, D39 |
| 5.8 | Avoin | Rajattu metriikkasanasto | Älä käytä ajotunnisteita, polkuja tai käyttäjiä metriikkalabeleina. | P2 | D5, D34 |
| 5.9 | Avoin | Manifestien regressio | Renderöinti, lukitut CRD:t, palvelinpuolen dry-run ja todellisen Podin vertailu. | P2 | D19, D28, D32, D50 |
| 5.10 | Avoin | ★ Hallittu purku ja palautus | Tarkista kiintiö, omistajuus ja ympäristötunniste. Todisteet säilyvät Podin ja Jobin poistuessa. Palauta testipoolin asetukset ja osoita, ettei muiden resursseja muutettu. | P2 | D30, D40 |

**Portti 5.** Toista vaiheiden 0–4 kontrollit kohdeklusterissa ja todista hallittu purku. Suojauspuutetta ei voi kuitata pelkällä kirjallisella poikkeamalla. Suorituskykyeroista saa tehdä perustellun muutospäätöksen.

## Vaihe 6 · Kuorma ja häiriöt

| ID | Tila | Työ | Hyväksymisehto tai näyttö | Prioriteetti | Päätökset |
|---|---|---|---|---|---|
| 6.1 | Avoin | 1, 4 ja 8 työtilaa | Eri työtilat ja budjetit, mallipaikkojen määrä erillinen muuttuja. | P2 | D17, D31 |
| 6.2 | Avoin | Keskeytys ja uusinta | Uusi yritys, puhdas levy. Ei kaksoisvientiä tai vanhaa tunnistetta. | P2 | D11, D20, D33 |
| 6.3 | Avoin | Anturin kustannus | Parittainen realistinen vaaraton kuorma, raportoitu otos, mediaani, p95 ja hävikki. | P2 | D1 |
| 6.4 | Myöhemmin | Kylmä ja lämmin käynnistys | Mittaa sama päätepiste. Ota pooli käyttöön vain osoitetulla hyödyllä ja puhtaudella. | P3 | D2 |
| 6.5 | Avoin | Kustannus hyväksyttyä muutosta kohti | Huomioi epäonnistumiset, laskenta, tallennus, jonotus ja ihmisen työ. | P2 | D36 |
| 6.6 | Avoin | ★ Työpaikkojen ja mallijonon yhteiskoe | Erillinen CPU-pooli, ensin yksi mallipaikka. Tarkista neljän työtilan kiintiöraja ja seuraavan työn jonotus. Kahdeksan samanaikaista vaatii oman mitoituksen. Ei siirtymistä pilveen. | P2 | D17 |

**Portti 6.** Nolla sekoittunutta tulosta, vanhentunutta oikeutta tai moninkertaista vientiä. Kustannukset ja latenssit mitattu. Ennen organisaatiopilottia vaaditaan palautusharjoitus, sovittu tietoluokitus ja hälytysten vastaanottaja.
