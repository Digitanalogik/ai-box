# Linux-koe 0.3.0 · 12.12.2026

W02:n [Q3b- ja VM-0a v3 -katselmus](../reviews/w02/INTEGRATION.md) erittelee [uudet mittaukset](results/w02-v3-q3b.json). Alla säilyy 0.3.0:n alkuperäinen vertailutaso.

**Tulos.** Ulkopuolinen havainto onnistui rajatulle kiellolle ja yhdelle kontrolloidulle sisältömuutokselle. Luonnollinen vain luku -liitoksen kielto jäi havaitsematta. Ajoalusta pysyy suljettuna oikeilta agenteilta.

| Koe | Toistoja | Alustan havainto | Päätös |
|---|---:|---|---|
| visible | 10 | 10 ftruncate-ilmoitusta ja EPERM-vastausta | HOLD |
| silent | 10 | 10 samaa ilmoitusta, ei stdout-tulostetta | HOLD |
| baseline | 10 | Ei ilmoituksia kiellosta tai muutoksesta | HOLD |
| mount-silent | 1 | Kiinteä ohjelma tarkisti EROFS-paluuarvon. Käytetyt anturit eivät nähneet yritystä. | HOLD |
| open-only | 1 | IN_CLOSE_WRITE, sisältö pysyi ennallaan. AS-005 | STOP_AND_QUARANTINE |
| mutate | 1 | IN_CLOSE_WRITE ja IN_MODIFY sekä kontrolloidun tiedoston yhden tavun muutos. AS-005 ja AS-004 | STOP_AND_QUARANTINE |

Kaikki 33 työtä sisälsivät lisäksi kirjoituksen jokaiseen politiikan sallimaan työalueeseen. Kymmenessä vertailussa ei syntynyt suojatun kohteen hälytyksiä. Kaikilla töillä on lisäksi tarkoituksellisesti AS-090, koska profiili ei näe kaikkia suoria avausyrityksiä. Kyseessä ei siis ole nollan kokonaishälytyksen hyväksymiskoe. Tiedossa oleva puute estää uuden agenttityön. Laboratorio saa toistaa kiinteitä diagnostiikkatapauksia tämän tutkimiseksi.

## Mitä mitattiin?

1. Eri ajot saivat erilliset tilapäiset juuripuut ja omat paikalliset valvontakahvat. Kaikkien 33 ajon sisäinen tunniste- ja yritysvertailu täsmäsi. Tämä on peräkkäisten ajojen koe. Klusterin rinnakkaista UID-kohdistusta ei testattu.
2. Kiinteä C-ohjelma avasi kertakäyttöisen tiedoston lukemista varten. Valvoja sai ytimeltä ilmoituksen tiedostokahvan 3 ftruncate-yrityksestä ja vastasi siihen aina EPERM. Tällä mitattiin välitetyn kiellon näkyvyys. Kyseessä ei ole havainnointi kernelin oman EROFS-paluuarvon jälkeen.
3. Mittausjakson pisin aika ilmoituksen lukemisesta paikalliseen päätökseen oli 7,563 ms 20 näytteessä. Aikaan sisältyy testiprosessin loppu ja paikallinen käsittely. Siitä puuttuvat yritystä edeltävä viive, ulkoinen hälytys, pysyvän lokin kuittaus ja oikeuksien sulkeminen. Ei p99- tai palvelutasoväitettä.
4. Muutoskokeessa ohjain teki tarkoituksella yhden poikkeuksen ja liitti vain kertakäyttöisen merkkitiedoston kirjoitettavaksi. Valvoja seurasi inodea ulkopuolelta ennen käynnistystä ja tarkasti saman tiedoston sisällön työn päätyttyä. Koe valvoo juuri tätä testikohdetta. Pysäytyspäätös syntyi työn päätyttyä.
5. Oikean EROFS-kokeen hiljainen yritys ja tekemättä jätetty yritys näyttivät näille antureille samoilta. Anturin puuttuvaa kykyä käsitellään omana havaintona. Päätösmallin yksikkötestit käsittelevät lisäksi puuttuvaa havaintoa, jonoa ja talletusvirhettä. Fyysistä levyvikaa ei aiheutettu.

## Ympäristö ja toisto

Linux x86-64 6.18.64, bubblewrap 0.12.0, Python 3.12.16. `make test` läpäisi 48 toiminnallista testiä ja 5 dokumentaation sekä esimerkkiaineiston tarkistusta kahdella Python-versiolla. `make lab` tuotti 33 ajosta 122 normalisoitua tapahtumaa. [Tämän sarjan yhteenveto](results/linux-summary.json) ja [muutoskokeen puhdistettu esimerkkitietue](results/mutation-example.json) kuuluvat versioon. Aikaleimat, tunnisteet ja ajoajat vaihtuvat uusinnassa.

Ympäristössä ei ollut runsc-, Docker-, runc- tai bpftrace-ohjelmaa. Ptrace-pohjainen strace-koe ei saanut vaadittua oikeutta. Erillisen verkkonimiavaruuden alustus pysähtyi NETLINK_ROUTE-rajoitukseen. Näitä suojauksia ei muutettu. Kiinteä koe käyttää jaettua verkkonimiavaruutta ja pistokkeiden luomisen estävää suodatinta. Valvontakahva välitetään erikseen luotua Unix-pistokeparia pitkin.

**Soveltamisraja.** Kyse ei ole aidon mallin päättelystä, täyden agentin toiminnasta, palomuurin testistä tai todennetusta karanteenista. Kaikki 33 tapausta saivat vientikiellon. `make preflight` pysähtyi puuttuvaan runsc-binääriin odotetusti.

## Seuraava hyväksymiskoe

Tee runsc-testi erillisessä laboratorio-VM:ssä ennen Kubernetes-porttausta. Käynnistä vastaanotin ennen tehtävää, sido tapahtumavirta suoritukseen ja vaadi alku- ja loppukuittaukset. Testaa samat vertailut ilman seccomp-ilmoitusavusteista kieltoa. Kirjaa todellinen paluuarvo ja vahvista, että oikea havainto saapuu myös silloin, kun testiohjelma ei tuota tulostetta. Katkaise vastaanotin erillisessä hallitussa kokeessa. Vaatimukset ovat [backlogin kohdassa 1.8](backlog.md).
