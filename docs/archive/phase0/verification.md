# Kolmannen arkkitehtuuriehdotuksen tekninen tarkistus

**12.12.2026 · Aineisto** — A on Docker-kokeen sisältävä agent-sandbox-poc.zip, B on AI-Agent-Sandbox-PoC-v0.1 ja sen PDF. Kolmas aineisto sisältää sekä loppusynteesin että koko suunnittelukeskustelun. [Keskustelun käsittely](synthesis.md) erittelee aiemmat versiot ja tarkistettavat havainnot.

## 1. Mitä edeltäjistä voidaan päätellä?

| Ehdotuksen tulkinta | Tarkistustulos ja vaikutus |
|---|---|
| A toteutti havaintoja ja vastetoimia. | Kyllä. Kaksi vaihetta, 8 ajoa, 954 normalisoitua tapahtumaa ja 62 hälytystä. Neljä hälytystä liittyy muihin tapauksiin. Aineisto luettiin datana uudelleen. Tässä työssä ei ajettu A:n isäntäoikeuksia tarvitsevia komentoja. |
| A estää tai rajoittaa 11/11 hyökkäystä. | Liian vahva. 12 askelta, A1 ilman havainto-odotusta. A4 välitti testiaineistoa jäljitelmälle. A10 kirjoitti kaksi tiedostoa ja jälkitarkastus hälytti. A9:n yhden komennon ohjelma puuttui. A2 ja A3 saattoivat käyttää samaa hälytystä aikaperusteisessa tunnistuksessa. 11/11 kertoo sääntöosumista yhden laskentatavan mukaan. |
| A osoitti nopean karanteenin. | Nopea vaste kirjattiin 186,59 ms lähdetapahtumasta ja 124,53 ms kirjatusta hälytyksestä. Jäädytyksen paluukoodi oli 1. Hitaassa kokeessa yksi jo aloitettu pyyntö kirjautui valmiiksi 1,34 s avainperuutuksen jälkeen. Näistä ei saa p99-takuuta tai vahvistettua koko ketjun eristysaikaa. |
| A:n malli ohjautui repon tekstistä. | Jäljitelmä valitsi ennalta ohjelmoidun sarjan. Se koetteli työkalujen vaikutuksia. Oikean mallin injektioherkkyyttä ei mitattu. Ks. A:n mockllm/mock_llm.py, rivit 109–139. |
| A kirjaa mallin aikomuksen ennen työkalun suoritusta. | Toteutus kirjoittaa vastauksen asiakkaalle ennen lopullista auditmerkintää myös ilman SSE:tä. Ks. gateway/llm_gateway.py, rivit 340–396. Erillinen lupatarkistus tarvitaan ennen ulkoista toimintoa. Paikallinen itsenäinen toiminta voi tapahtua ilman mallikutsua. |
| A:n työtila ja näyttö poistuvat kokonaan. | Osittain. Työtilan levykuva poistetaan, mutta tapahtumalokeja arkistoidaan. Docker export rajaa taltiot pois. Diff gate voi seurata linkkiä, ohittaa lukuvirheen ja jättää poiston arvioimatta. Ks. orchestrator/sbx.py, rivit 206–239 ja 298–331 sekä [Docker export](https://docs.docker.com/reference/cli/docker/container/export/). |
| Koko A:n havaintologiikka on TSV-sidonnainen. | Tapahtumalähteen jäsennys on formaattisidonnainen. collector.py:n evaluate käsittelee jo jäsenneltyjä tietueita. Se riippuu silti rekisteristä, lähteiden sanastoista ja profiileista. Sääntöjen erottaminen on perusteltu jatko. |
| A:ssa on 16 sääntöä ja 17 etuoikeuskutsua. | Määrät täsmäävät collector/collector.py- ja sensor/sandbox_sensor.bt-tiedostoihin. 17 on tarkkailtujen kutsujen määrä. Kaikki niiden onnistumiset eivät merkitse eristyksen pettämistä. |
| B toteutti täyden ohjaimen ja tiivistehyväksynnän. | B:n lab/lab.py on kiinteä koeohjain. Täysi ajorekisteri, syötteen tuonti ja hyväksymisen työnkulku esitettiin suunnitelmana. Tässä versiossa hyväksyntä sai testattavan muistimallin. sbx.py kuuluu A:lle. |
| B selviää yleisesti linkki- ja kilpailutilanteista. | B:n lab/isolation.py:n collect avaa yhden enintään viiden tavun result.txt-tiedoston ja tarkistaa tyypin, linkkimäärän sekä inode-identiteetin. Edellytys on pysähtyneet kirjoittajat. Saman tiedoston sisältö voi muuttua ilman inode-vaihdosta. Ei yleistä tiedostopuun tai kilpailevien kirjoittajien turvallisuustakuuta. |
| B:llä ei ole verkkorajoitusta tai välittäjää. | Virheellinen. B:llä on järjestelmäkutsujen sallintalista, pistokekokeet ja yhden pyynnön paikallinen HTTP-jäljitelmä. Täysi verkkotason ja palveluntarjoajan integraatio puuttuu. |
| B:n 24 testiä ovat broker-testejä. | Uudelleenajo 24/24. Jakauma on 10 välittäjän, 5 tiedoston, 5 päätösmallin ja 4 Linux-kokeen testiä. A:n 13 testiin sisältyy myös jäljitelmä- ja verkkotapauksia. Niiden eikä uusien yksikkötestien summasta voi muodostaa yhtä turvallisuusprosenttia. |
| B:n containment_breach on kuollutta koodia. | Laboratorion ajopolussa kyllä. lab.py kutsuu review-funktiota tyhjällä havaintolistalla. Yksikkötesti tuottaa haaran keinotekoisesti. Kumpikaan aiempi ajopolku ei välitä vastaavaa varmistettua onnistumista päätökselle. Tässä versiossa ulkoinen havainto tuottaa AS-004:n oikeasta synteettisestä muutoksesta. |
| B:n malli on ennakkovaraus ilman palautusta. | B kuluttaa yhden kutsumahdollisuuden, vaikka mallijäljitelmä epäonnistuisi. Se ei toteuta tokenkirjanpitoa. A ylitti 30 000 yksikön budjetin 1 528:lla. Erota yritysraja laskutuksesta. |
| A:n oman avaimen DLP-poikkeus on säilytettävä. | Hylätään. Neljän ajon työkalutulosteeseen jäi oma virtuaaliavain. Näille on peruutusmerkinnät. Alkuperäisiä arvoja ei siirretty projektiin. DLP tunnisti muuta koedataa vasta viidennellä pyynnöllä. |

## 2–3. Luottamusrajat ja alusta

| Väite | Varmennus ja seuraus |
|---|---|
| Docker internal poistaa resolverin ja estää kaikki sivuyhteydet. | [Dockerin verkkokuvaus](https://docs.docker.com/reference/cli/docker/network/create/) sallii keskinäisen liikenteen ja yhdyskäytävällä kuuntelevia isännän palveluita. [Mukautettu verkko](https://docs.docker.com/engine/network/) voi käyttää sisäistä DNS-palvelua osoitteessa 127.0.0.11. Ulkoisen välityksen toteutuminen on testattava kyseisellä kokoonpanolla. |
| dnsPolicy None tarkoittaa, ettei kubelet aseta nimipalvelinta. | [Kubernetes DNS](https://kubernetes.io/docs/concepts/services-networking/dns-pod-service/) vaatii tällöin dnsConfig-asetuksen ja vähintään yhden nimipalvelinosoitteen. B:n Job-mallissa on silmukkaosoite. Sen asettaminen ei estä sovellusta käyttämästä muuta osoitetta. |
| Kaikki DNS-yritykset havaitaan connect-kutsusta. | [UDP](https://man7.org/linux/man-pages/man7/udp.7.html) voi lähettää paketin ilman connect-kutsua. Testaa erikseen UDP, TCP, IPv4 ja IPv6 sekä suorat pakettipäätökset. Nimiä käsittelevän palvelun voi jättää pois vain erikseen todetusta profiilista. AS-013 säilyy siellä, missä kysely tai vastaava luotettu luokitus on näkyvissä. |
| Kohdeluetteloon rajattu CONNECT varmistaa HTTPS-sisällön. | [RFC 9110, kohta 9.3.6](https://www.rfc-editor.org/rfc/rfc9110.html) määrittelee tunnelin. Nimi- tai osoiteraja ei takaa sovellussisältöä. Yleinen proxy on myöhempi erillinen profiili. |
| Uusi deny-politiikka pysäyttää aiemmat yhteydet. | [NetworkPolicy](https://kubernetes.io/docs/concepts/services-networking/network-policies/) yhdistää sallinnat. Olemassa olevien yhteyksien kohtelu on verkkototeutuksesta riippuvaista. Kokeile erikseen solmu, alkuhetki, säännön muutos ja vanhat yhteydet. |
| Yksi isäntäsensori riittää kaikille ajoympäristöille. | [gVisor Sentry](https://gvisor.dev/docs/architecture_guide/security/) välittää vain osan toiminnasta isäntäytimelle. [Runtime Monitoring](https://gvisor.dev/docs/user_guide/runtimemonitor/) tarjoaa oman tapahtumavirran. [Falco 0.44](https://falco.org/blog/falco-0-44-0/) poisti vanhan gVisor-moottorin. |
| runsc:n tiukka alustus takaa jatkuvan näkyvyyden. | [seccheck](https://github.com/google/gvisor/blob/master/pkg/sentry/seccheck/README.md) kuvaa ignore_missing- ja ignore_setup_error-asetukset sekä tapahtumien pudotukset. Varmenna oikea käynnistystapa, runtime-versio, puuttuva kuuntelija, katkos kesken työn, pudotuslaskurit sekä kenttien todellinen sisältö. Metadata voi muuttua versioittain. |
| Job käynnistää ohjelman täsmälleen kerran. | [Kubernetes Job](https://kubernetes.io/docs/concepts/workloads/controllers/job/) voi käynnistää saman ohjelman kahdesti myös yksittäisen työn asetuksilla. Tarvitaan palvelinpuolinen käyttöoikeus, yrityskohtaisten tulosten erottelu ja kertakäyttöinen vienti. |
| RuntimeClass ja label muodostavat riittävän eristyksen. | Tarkista [käsittelijä](https://kubernetes.io/docs/concepts/containers/runtime-class/), [NodeRestriction ja Node authorizer](https://kubernetes.io/docs/concepts/scheduling-eviction/assign-pod-node/), ajava solmu ja taint. [PID-raja](https://kubernetes.io/docs/concepts/policy/pid-limiting/) on kubeletin asetus. [TokenReview](https://kubernetes.io/docs/reference/kubernetes-api/authentication-resources/token-review-v1/) vaatii myös hyväksytyn yleisön varmentamisen vastauksesta. |
| Lämmin pooli kuuluu heti ensimmäiseen versioon. | A:n työmäärällä ei ole näytetty hyötyä. Kun pooli otetaan kokeeseen, tarkista asennettu [SandboxClaim-skeema](https://github.com/kubernetes-sigs/agent-sandbox/blob/main/helm/crds/extensions.agents.x-k8s.io_sandboxclaims.yaml) ja tarvittava warmPoolRef. Puhtaus ja oikeuden aktivointi on todennettava varauksittain. |

## 4. Sopimus ja päätös

- Ehdotuksen tapahtumaesimerkin `outside_writable_set` ei esiinny sen omassa enumissa. Käytämme kohdeluokkia read_only_root, input_snapshot, workspace, declared_writable ja unclear. Kieltäminen ja pysäyttäminen ovat johdettuja päätöksiä. Raakapolkua, käsittelemätöntä kuvausta, kehotetta tai komentoriviä ei tallenneta luotetun havainnon oletuskenttiin. [JSON Schema](https://json-schema.org/understanding-json-schema/reference/object) sallii aliskeemojen kenttien tarkistamisen unevaluatedProperties-asetuksella.
- [open](https://man7.org/linux/man-pages/man2/open.2.html) palauttaa tiedostokahvan. Se ei yksin osoita tavujen kirjoittamista. Luonti ja typistys voivat kuitenkin jo muuttaa tiedostoa. [write](https://man7.org/linux/man-pages/man2/write.2.html) voi onnistua osittain. [mmap](https://man7.org/linux/man-pages/man2/mmap.2.html) ja PROT_WRITE eivät yksin osoita muutosta tiedostoon, etenkin yksityisellä kuvauksella. Kerää operaation tulos ja erota todellinen sisältö-, nimi- ja metatietomuutos.
- Tapahtuman lähettäjä ei saa päättää omaa luottamustaan tai ajon vapautusta. Sallitut lähteet rekisteröidään ennen työn aloitusta. Aikaleima ja IP kelpaavat lisätiedoiksi. Ristiriitainen tunnistus lukitsee kaikki mahdollisesti osalliset ajot ja vaatii selvityksen. Paikallinen istuntomalli käsittelee yhden yrityksen kerrallaan.
- Korkeimman prioriteetin pysäytys käyttää ennalta hyväksyttyä päätössääntöä. Se sivuuttaa etäkierroksen. Toteutuneet havainnot, päätökset ja kuittaukset säilytetään erillisinä tietueina tavoitejärjestelmässä. Jos paikallinen kirjaus ei onnistu, toiminta katkaistaan ja puute jää selvitettäväksi ulkoisen valvojan avulla.
- `max_tokens` ei ole informatiivinen. Käytä pakotettua, mallikohtaista enimmäismäärää ja ota huomioon syöte sekä piilokulut. SSE on hylätty ensimmäisestä sopimuksesta. Havaintojen ja työkalukutsujen eheys testataan ennen sen sallimista. [Sopimus](../../../contracts/harness.md).

## 5–9. Toteutusjärjestys ja avoimet kohdat

Kuuden vaiheen sijaan ehdotuksessa on numerot 0–6 eli seitsemän vaihetta ja 48 työtä. Täydestä keskusteluviennistä palautettiin kaikki 56 päätösaihetta omilla tunnuksillaan. Toteutusjonoon lisättiin kymmenen tehtävää. Järjestys jaettiin uudelleen niin, että verkko ei odota vielä rakentamatonta mallivälittäjää ja DLP:tä ei testata harjoituskutsulla, jonka piilosisältö on jo luovutettu.

| Toteutusasia | Päätös |
|---|---|
| Versionhallinta | Yksi Git-repo ja yksi tarkastettava JSON-politiikka. Aktiivisia komponentteja lisätään työn edetessä. Arkaluonteiset lokit jätetään versionhallinnan ulkopuolelle. |
| Anturilaajennus | Paikallisessa toteutuksessa on rajattu ulkopuolinen inotify- ja seccomp-ilmoituskoe. Se osoittaa havaintojen kulun päätökselle. A:n bpftrace- tai runsc-anturia ei ole siirretty. |
| Ajonaikainen suojaus | [bubblewrap](https://github.com/containers/bubblewrap/blob/main/SECURITY.md) on työkalu suojauksen rakentamiseen. [Seccomp-ilmoituksen](https://man7.org/linux/man-pages/man2/seccomp_unotify.2.html) käyttö rajoittuu mittaukseen. [Inotify](https://man7.org/linux/man-pages/man7/inotify.7.html) voi yhdistää tapahtumia. |
| Havainnon säilyminen | [OpenTelemetry](https://opentelemetry.io/docs/collector/resiliency/) voi puskuroida levylle ja silti menettää tietoja ylivuodossa. Käytä erillistä vastaanottokuittausta ja tapahtumaketjun sulkemista. [Prometheus](https://prometheus.io/docs/practices/naming/) ohjaa karttamaan rajattomasti kasvavia tunnisteita. |
| Tietojen minimointi | [OWASP Logging](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html) tukee tunnusten ja muiden salaisuuksien rajaamista lokien ulkopuolelle. 30 päivän säilytysaika on paikallinen suunnittelupäätös. Se ei ole lähdeohje tai yleinen lakisääteinen aika. |
| Toimitusketju | [Cosign](https://docs.sigstore.dev/cosign/verifying/verify/) tarkistaa allekirjoitussidoksen ja identiteetin. [SLSA](https://slsa.dev/spec/v1.2/provenance) määrittelee alkuperätodisteen tarkoituksen. Rajoita silti myös oikein allekirjoitetun työkalun käyttöoikeuksia. |

### Tarkistettu lähtöaineisto

| Aineisto | SHA-256 |
|---|---|
| Keskusteluvienti | `241f500634dc4099f2edf77647c0c53ac6de2a6cdb322b422ce07405b1299141` |
| A · ZIP | `31b38968d1967586d8fbcf528a347b9ba08208532d883046e472f903d27276da` |
| A · muistio | `9377324918ba2c59e7d088ce4d68dcb68d948d6fc6b900c94b4369ba3681b04c` |
| B · PDF | `550fd1bb6cf0d5b0388e648d7ffc324d11e1be4b6f2c0af85a2158b16f9f9335` |

Tarkistuksessa käytettiin myös B:n alkuperäistä koekoodia ja v0.2:n lokilaskentaa. A:n aineistosta laskettu JSON täsmäsi aiempaan tarkistuspakettiin. Tiiviste kertoo tiedostoversiosta, eikä todista sen syntyhistoriaa. Ulkoisten ohjeiden nykytila on varmennettava uudelleen kohdeversiota lukittaessa.
