# Katselmoinnin lähtötilanne · 13.12.2026

Nämä tulokset koskevat alkuperäistä Qwen-toimitusta sekä Clauden erikseen kokeiltua luonnosta. Integraatioversion tarkistukset ovat erillisiä.

- Qwenin haara päättyi versioon `2e5c25846313ce8c47dc5628d35d1714f583b609`. Neljä viimeistä committia siirtyi alkuperäisen historian katselmointihaaraan poimintoina `1292a8a`, `1059173`, `403fa09` ja `113e4f6`. Koodi ja testit vastasivat tavuilleen Qwenin versiota. Päärepon omat rinnakkaistyöohjeet, aputyökalut ja katselmukset säilyivät.
- [Syötteet ja lähtömittaukset](results.json) sisältää kaksi erillistä sarjaa. q2 on Qwenin HEAD. sketch on sama versio, jonka ainoa muutos on Clauden luonnos. Komentojen review ja review-lab vastineet ovat reviews/d44ef6a/run_review.py --q2 ilman Linux-koetta ja sen kanssa. Ohjelmat q2_review.py ja n1_detail.py ovat Clauden toimittamat.
- Uusi receiver_extra.py käyttää synteettisiä virheitä. Seitsemän tapausta epäonnistui Qwenin versiossa ja neljä vielä luonnoksessa. Vaatimus estää epävarma account ja resolve sekä sulkea pääsy virheellisessä avauksessa on D14:n tarkennus. Väärä lähde jäi HOLD-tilaan myös alkuperäisessä. Sen lisäkoe kaatui vastaanottimen vuotamaan poikkeukseen.
- VM-0:n alkuperäistä ZIPiä vastaan ajetut kolme erillistä ohjelmaa vaativat aineiston täsmällisen tiivisteen. host_checks.py käyttää pelkkiä komentokorvikkeita. evidence_checks.py muodostaa synteettiset aineistot. profile_check.py tarvitsee lisäksi paikallisen gVisorin lähderepon. Aja tavallisena käyttäjänä Pythonin valitsimilla -IB ja anna arkistopolku ensimmäisenä parametrina. Ohjelmien paluuarvo 0 tarkoittaa havaintojen toistumista.
- [Isännän komentopyynnöt](host-mocks.json), [synteettiset vastakokeet](vm-evidence.json) ja [profiilien lähdevertailu](vm-profile.json) eivät sisällä oikeaa VM-ajoa. Alkuperäisiä VM-komentosarjoja ei saa käyttää oman koneen luonnin tai siivouksen ohjeena. Vanhojen katselmointien tehtäväkortit kuvaavat historiaa.

Vastaanottimen tarkistukset voi ajaa projektin juuressa.

```bash
python3 -B reviews/2e5c258/q2_review.py -v
python3 -B reviews/2e5c258/receiver_extra.py
python3 -B reviews/2e5c258/n1_detail.py
```
