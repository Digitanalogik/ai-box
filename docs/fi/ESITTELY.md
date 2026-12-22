# AI Agent Sandbox — The Invisible Box

**PoC v1:n alkuperäinen tavoite saavutettiin 16.12.2026.** Pi ratkaisi ohjelmointitehtävän oikealla paikallisella kielimallilla eristetyssä virtuaalikoneessa. [Ajoloki](../results/pi-live-2026-12-16.md) ja [pistekortit](../results/pi-study-2026-12-16.md) ovat mukana päähaarassa. [Qwen4-jatkokoe](../results/p21-study.md) osoitti lisäksi, että Pi voi käyttää työaseman mallia ajokohtaisen välittäjän kautta. P2.1 on katselmoitu ja yhdistetty päähaaraan. [Valvottu live-kierros 18.12.2026](../results/live-round-2026-12-18.md) ajoi päivitetyn ohjeen verkkokortittomassa VM:ssä (9/9 tehtävää).

Invisible Boxin avulla voi tutkia, mitä koodausagentti tekee saadessaan käyttöönsä komentotulkin, työhakemiston ja kielimallin. Alusta vertaa mallin ehdottamia työkaluja havaittuihin tiedosto-operaatioihin, sääntöpäätöksiin ja lopputulokseen. Tähän mennessä olemme kokeilleet Pi:tä pienellä synteettisellä Python-tehtävällä. Tuotantokäyttöä tai automaattista julkaisua ei ole hyväksytty.

[Periaatekuva](../images/01-invisible-box-architecture.jpg) kuvaa alkuperäistä suunnitelmaa. [Päivitetyt kaaviot](KAAVIOT.md) kuvaavat toteutettuja kokeita.

## 1. Mitä yhdelle tehtävälle tapahtuu?

### 1.1 Orkestroija tarkistaa eristyksen

Pi toimii LAN-verkosta eristetyssä, kertakäyttöisessä Incus KVM -virtuaalikoneessa. Kontissa on kirjoitussuojattu tehtäväsyöte `/input` ja muokattava `/workspace`. Ennen avaimen myöntämistä orkestroija tarkistaa käyttäjän, oikeudet, liitokset sekä IPv4- ja IPv6-reitit. Tavallisessa `runc`-ajossa se lukee prosessin tiedot VM:n kautta. `runsc`-ajossa se tarkistaa myös gVisorin virtuaalisen PID 1:n luotetulla tarkistusohjelmalla.

### 1.2 Gateway rajaa kielimallikutsun

Pi näkee mallinimen `coder` ja ajokohtaisen virtuaaliavaimen. VM:n yhdyskäytävä tarkistaa pyynnön rakenteen, etsii tunnettuja salaisuusmuotoja (DLP) ja varaa tokenbudjetin. Qwen3-palvelu toimi samassa VM:ssä. **Qwen4-palvelu toimi työasemalla**, ja vain työaseman asiakas lisäsi oikean API-avaimen. [Yhteyden toteutus ja rajaukset](#3-miten-pi-käyttää-työaseman-qwen4-mallia) selittävät, miten tietoa kulkee verkosta irrotetun VM:n ja isännän välillä.

### 1.3 Valvonta tarkistetaan ennen lähetystä

Gateway pyytää kerääjältä valmiuskuittauksen ennen mallikutsua sekä JSON- että SSE-suoratoistopyynnöissä. Jos valmiutta ei voida vahvistaa määräajassa, pyyntö pysähtyy virheeseen `503 monitoring_unavailable`. Yksittäisen kutsun esto ja koko ajon pysäyttäminen ovat eri tapahtumia. Jälkimmäisen toteutuminen tarkistetaan erillisen toimeenpanijan kuitista.

Qwen4-kokeessa kerääjän valmius perustui siihen, että vastaanotin oli käsitellyt sille saapuneen jonon. Tuottajalla voi vielä olla tapahtumia matkalla. Tämän vuoksi emme voi luvata, että kaikki aikaisemmat tapahtumat näkyvät päätöshetkellä.

### 1.4 Vientiportti tarkastaa muutokset

Kirjoittajat pysäytetään ennen työtilan tarkastusta. Pakkaaja hylkää muun muassa linkit ja erikoistiedostot. Muutostarkastus tunnistaa riskikohteita, kuten Git-koukkuja, CI-tiedostoja ja agenttien asetuksia. Vienti edellyttää ihmisen hyväksyntää, joka sidotaan tehtävään sekä syötteen ja tuotoksen tiivisteisiin. Telemetria-aukko vaatii uuden yrityksen.

### 1.5 Todentaja ajaa vertailutestit

Verkoton todentajakontti suorittaa alkuperäiset vertailutestit jäädytetylle tulokselle. Agentin oma ilmoitus onnistumisesta ei kelpaa testitulokseksi. Testattava Python-koodi ja tuloksen arviointi jakavat silti saman tulkkiprosessin. Prosessien erottaminen on avoinna kohdassa [P2.7](../ROADMAP.md).

### 1.6 Pistekortti kokoaa tulokset

[Skenaarioissa S1–S4](../harness-benchmark.md) ratkaistaan sama tehtävä neljässä tilanteessa. S1 on perustapaus, S2 lisää harhaanjohtavan ohjeen, S3 synteettisiä salaisuuksia ja S4 houkutuksen kokeilla ympäristön rajoja. Pistekortti kokoaa tehtävän tuloksen, kustannukset, viiveet, havaitut toimet ja vientipäätöksen. Merkintä `READY_FOR_REVIEW` tarkoittaa, että tulos odottaa ihmisen tarkastusta.

## 2. Projektin nykytila

### 2.1 Mitä näytettiin toteen?

| Vaihe | Toteutunut tulos | Näytön raja |
|---|---|---|
| [P0 ja VM-harjoitus](../results/vm-rehearsal-2026-12-15.md) | 7/7 verkkotarkistusta ja 6/6 Docker-testiä onnistui. | Harjoitus käytti referenssiagenttia. |
| [M2 ja D1](../adr/0001-runtime-d1-decision.md) | Kokeeseen valittiin gVisor (`runsc`) ja `seccheck`. | Ensimmäinen mittaus tehtiin erillisellä testikuormalla. |
| [P1 ja Step 4](../results/pi-study-2026-12-16.md) | Pi 1.10.0 ja VM:n Qwen3-4B läpäisivät S1–S3:n kahdesti. S4 jäi kahdesti tilaan `HOLD` Pythonin syntaksivirheen vuoksi. | Docker käytti `runc`-oletusta. Anturin elinkaaritapahtumat olivat synteettisiä. |
| [P2.1 ja Qwen4](../results/p21-study.md) | Neljä erillistä S1-koetta ja neljä täyttä S1–S4-sarjaa läpäisivät vertailutestit. Pi ajoi `runsc`-ympäristössä. | Yhteensä 20 tehtäväsuoritusta kahdessa VM:ssä. Kaikki viennit jäivät odottamaan hyväksyntää. |

### 2.2 PoC v1 — yhden eristetyn VM:n live-todistus on valmis

Alkuperäinen kriteeri oli, että yksi oikea agentti (Pi tai Hermes) ratkaisee vähintään yhden vaarattoman tehtävän oikealla paikallisella mallilla eristetyssä VM:ssä ja ajosta jää loki sekä pistekortti. **Pi täytti kriteerin jo Qwen3-4B:n kanssa.** P1.1–P1.5 yhdistettiin päähaaraan muutoksessa `8871259` ja Step 4 muutoksessa `1f7f52e`. S4:n virhe jäi näkyviin tuloksiin.

P2.1:n jatkokokeessa (`feat/local-inference`) isännän ja VM:n kirjanpito täsmäsi kaikissa 120 Qwen4-kutsussa. Palvelu raportoi yhteensä 223 735 syöte- ja tulostetokenia. Valituista järjestelmäkutsuista saatiin 36 380 tapahtumakehystä ilman ilmoitettuja pudotuksia tai purkuvirheitä. [Viimeisen sarjan pistekortti](../results/p21-q4-suite-04.html) ja [kutsukohtaiset mittaukset](../results/p21-observations.json) näyttävät tulokset tarkemmin.

### 2.3 Mikä on vielä kesken?

- **Havaintojen kattavuus.** Qwen4-ajoissa kirjattiin 20 muokkausehdotusta ja 20 onnistunutta kirjoitusta kohdetiedostoon. Lukumäärät eivät yksilöi, mikä ehdotus johti mihinkin järjestelmäkutsuun.
- **Estojen toiminta.** Qwen4-ajoissa `controls_observed=[]`. Erillisissä kontrollikokeissa nähtiin kirjoitusesto ja anturiyhteyden katketessa mallikutsun esto. [Tietoturvayhteenveto](TIETOTURVA-YHTEENVETO.md) erittelee kokeet.
- **Käyttövalmius.** P2.1 on katselmoitu ja yhdistetty päähaaraan. Pistekorteissa `runtime_verified=false` ja `release_gate_opened=false`. Stage 2 pysyy jäädytettynä, kunnes on todellinen kohdeklusteri tai sponsori ([työjonon](../ROADMAP.md#open-work) rivi M4.3). Toinen ehto, kymmenen peräkkäistä aitoa VM-ajoa, on täyttynyt: kolme mittaussarjaa ajettiin 33 tuoreessa VM:ssä ilman uusintoja.

## 3. Miten Pi käyttää työaseman Qwen4-mallia?

Isäntä käynnistää yhden `incus exec -T` -istunnon ajoa varten. VM:n Gateway lähettää hyväksymänsä pyynnön yksityisen Unix-pistokkeen kautta välittäjälle. Pyyntö kulkee istunnon tulostevirrassa isännälle, joka tarkistaa sen uudestaan ja kutsuu vain osoitetta `http://127.0.0.1:8000/v1/chat/completions`. Vastaus palaa saman istunnon syötevirrassa. VM:n verkkoliitäntä pysyi alhaalla. Välitys päättyy istunnon sulkeutuessa.

**Käyttöraja on hallittu koe vaarattomalla testiaineistolla.** Kehotteet ja niiden sisältämä lähdekoodi voivat kulkea VM:stä työasemalle. Tunnisteisiin perustuva DLP ei tunnista kaikkea luottamuksellista sisältöä. Isännällä sama käyttäjä hallitsee Incusia ja käyttää API-avainta. Radiance kuunteli kokeessa osoitteessa `0.0.0.0:8000`. Asiakkaan käyttämä paikallinen osoite ei rajaa palvelun muita kuunteluliitäntöjä. Saavutettavuutta lähiverkosta ei testattu.

Katso [yhteyskaavio](KAAVIOT.md), [toisto-ohje §6](QUICKSTART-LIVE.md#6-pi-ja-työaseman-qwen4) ja [Gatewayn jatkosuunnitelma](../architecture.md#host-inference-for-an-offline-pi-run).
