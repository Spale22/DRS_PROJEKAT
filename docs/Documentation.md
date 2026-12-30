# Kraj Vode

Kraj Vode pomaže ribolovcima da pronađu mesta za pecanje, provere vremensku
prognozu i vode dnevnik ulova. Autori objavljuju lokacije i savete za ribolov.
Administratori razmatraju zahteve za ulogu autora, upravljaju nalozima i generišu
izveštaje.

React aplikacija radi u pregledaču. Nginx isporučuje aplikaciju i prosleđuje
zahteve servisu Engine, koji koristi Flask. MySQL čuva podatke o ribolovu i
fotografije. Redis čuva sesije, keširane rezultate i pozadinske poslove, a služi
i za prenos obaveštenja u realnom vremenu.

Za demonstraciju prvo otvori odeljak **Lokalno pokretanje**, pa redom prođi
kroz scenarije 1–3. Sve navedene API putanje imaju prefiks `/api/v1`.
WebSocket koristi putanju `/ws` bez tog prefiksa.

<details>
<summary>Arhitektura — kako sarađuju četiri kontejnera</summary>

```mermaid
flowchart TD
    Browser[React u pregledaču] <-->|Stranice, zahtevi i obaveštenja| Client[Client: Nginx]
    subgraph Engine
        API[Flask API i WebSocket]
        Jobs[RQ dispečer i podređeni procesi]
    end
    Client <-->|HTTP i WebSocket| API
    API --> SQL[(MySQL)]
    API <--> Redis[(Redis)]
    Redis <-->|Poslovi i rezultati| Jobs
    Jobs --> SQL
    Jobs --> Weather[Open-Meteo]
    Jobs --> Mail[SMTP server]
```

Pregledač pristupa aplikaciji preko jedne adrese. API i dispečer dele kontejner
Engine, a zasebni procesi preuzimaju prognozu, generišu PDF i šalju imejlove,
pa obrada HTTP zahteva ne mora da čeka završetak tih poslova.

- **Client** isporučuje React aplikaciju i prosleđuje zahteve za
  `/api` i `/ws`. Pregledač učitava delove mape direktno sa servisa OpenStreetMap.
- **Engine** pokreće Flask preko Gunicorn servera i jedan dispečer za Redis
  Queue (RQ). Dispečer naizmenično preuzima poslove iz redova `weather`,
  `reports` i `emails`. Izvršava jedan po jedan posao, svaki u zasebnom
  Python procesu koji pokreće pomoću modula `multiprocessing`.
- **MySQL 8.4** čuva naloge, lokacije, interakcije, ulove i slike u trajnom
  skladištu (Docker volume). Potvrdom transakcije (commit) izmene se trajno upisuju.
- **Redis 7.4** čuva privremene podatke. Preko kanala Redis Pub/Sub prosleđuje
  događaje povezanim pretplatnicima bez čuvanja istorije. Ponovnim pokretanjem
  Redis servisa gube se sesije, keširani podaci, poslovi na čekanju i privremeni
  PDF fajlovi.

</details>

<details>
<summary>Demo scenario 1 — unos ulova i obaveštenje pratiocu lokacije</summary>

Koristi dva profila pregledača da bi svaki nalog imao svoje kolačiće.
Nakon prijave u oba profila potraži lokaciju **Dunav kod Zemunskog keja**.

1. U prvom profilu se prijavi kao `fisher1@demo.example.test`. Ovaj nalog već
   prati lokaciju. Ako je potrebno, izaberi **Prati lokaciju**.
2. U drugom profilu se prijavi kao `fisher10@demo.example.test` i izaberi
   **Dodaj ulov**. Za vrstu izaberi **Šaran**, unesi današnji datum, težinu
   **6 kg** i dužinu **70 cm**, pa izaberi **Sačuvaj ulov**.
3. U drugom profilu proveri **Dnevnik ulova**. U prvom potraži obaveštenje
   **Novi ulov na lokaciji koju pratite.** Novi ulov obara početni rekord od
   **5,8 kg**. Samo dodavanje lokacije u omiljene ne uključuje obaveštenja.

```mermaid
sequenceDiagram
    participant A as Ribolovac
    participant E as Engine
    participant M as MySQL
    participant R as Redis
    participant F as Pratilac
    A->>E: Pošalji ulov za lokaciju
    E->>E: Proveri sesiju, ulogu i podatke
    E->>M: Sačuvaj ulov i priloženu sliku
    M-->>E: Transakcija potvrđena
    E->>R: Objavi catch.created
    E-->>A: 201 Created i sačuvani ulov
    R-->>E: Prosledi događaj pretplatniku
    E->>M: Pronađi povezane pratioce
    E-->>F: Pošalji WebSocket obaveštenje
    F->>E: Osveži otvorenu listu ulova i rekord
    E-->>F: Osvežena lista ulova i rekord
```

Engine potvrđuje upis ulova pre objavljivanja događaja. HTTP odgovor i
obaveštenje mogu stići bilo kojim redosledom, a ulov ostaje sačuvan i ako
obaveštenje ne stigne.

Događaj prenosi samo `location_id` i `catch_id`. React označava listu ulova
za tu lokaciju, rekord i podatke o autorima za osvežavanje. Otvoreni prikazi
preuzimaju aktuelne podatke preko API-ja. Kada se veza ponovo uspostavi,
prikazi se osvežavaju bez ponovnog slanja starih obaveštenja.

</details>

<details>
<summary>Demo scenario 2 — preuzimanje prognoze i ocena uslova za ribolov</summary>

U detaljima lokacije izaberi **Prikaži prognozu** ili odaberi lokaciju na
stranici `/forecast`. Da bi prikazao pozadinsku obradu, izaberi lokaciju čija
prognoza još nije u kešu. Ako je prognoza sveža, Engine preskače tu obradu,
pa sledeće otvaranje iste lokacije može biti znatno brže.

```mermaid
sequenceDiagram
    participant B as Pregledač
    participant E as Engine API
    participant R as Redis
    participant W as Proces za prognozu
    participant O as Open-Meteo
    B->>E: Otvori prognozu
    E->>E: Pročitaj verziju lokacije iz MySQL baze
    E->>R: Nema rezultata u kešu, zakaži osvežavanje
    E-->>B: 202 pending i vreme do sledeće provere
    W->>R: Preuzmi posao iz reda
    W->>O: Zatraži satnu prognozu za koordinate
    O-->>W: Temperatura, vetar i pritisak
    W->>W: Izračunaj dnevne ocene
    W->>R: Sačuvaj rezultat za ovu verziju
    B->>E: Ponovo proveri prognozu
    E->>R: Pročitaj rezultat iz keša
    E-->>B: 200 fresh, ocene i preporuke
```

Pregledač ponavlja HTTP zahtev da bi preuzeo rezultat od servisa Engine.
Proces za prognozu kontaktira Open-Meteo, a pregledač prikazuje ocene
koje je izračunao Engine.

| Odgovor na `GET /locations/{id}/forecast` | Značenje |
| --- | --- |
| `202 pending` | Još nema upotrebljivih podataka. Odgovor sadrži zaglavlje `Retry-After` i polje `retry_after_seconds`. |
| `200 fresh` | Dostupni su prognoza i saveti za ribolov za najviše pet dana. |
| `200 stale` | Prikazuje se poslednja upotrebljiva prognoza uz oznaku da je zastarela. Osvežavanje je možda u toku. |
| `200 unavailable` | Nema upotrebljive prognoze. Ostali podaci o lokaciji i dalje su dostupni. |

Pregledač proverava rezultat na 2–5 sekundi dok je status `pending` ili dok uz
zastarelu prognozu stoji `refresh_pending: true`. Provere prestaju posle tri
minuta ili kada se prikaz zatvori. **Proveri ponovo** pokreće novu proveru.
I pri izboru **Osveži prognozu** važe pravila keširanja.

</details>

<details>
<summary>Demo scenario 3 — poređenje statistike aplikacije sa PDF izveštajem</summary>

Prijavi se kao administrator i otvori stranicu **Statistika** na putanji
`/admin/statistics`. Zahtev `GET /admin/statistics` vraća broj autora i
ribolovaca, njihov zbir bez administratora, broj lokacija i ulova, kao i
najčešće ulovljenu vrstu ribe. Početni skup podataka sadrži **25 ulova**.
Ako dodaš samo ulov iz prvog scenarija, ukupan broj raste na **26**.

```mermaid
sequenceDiagram
    participant A as Pregledač administratora
    participant E as Engine API
    participant R as Redis
    participant W as Proces za izveštaje
    A->>E: Izaberi Generiši PDF
    E->>R: Zakaži izveštaj za administratora
    E-->>A: 202 Accepted i ID posla
    W->>R: Preuzmi posao iz reda
    W->>W: Proveri ulogu i pročitaj statistiku iz MySQL baze
    W->>R: Sačuvaj privremeni PDF
    A->>E: Proveri status po ID-ju posla
    E->>R: Proveri vlasnika i status posla
    E-->>A: Izveštaj je spreman za preuzimanje
    A->>E: Izaberi Preuzmi PDF
    E->>R: Proveri vlasnika i učitaj PDF
    E-->>A: Pošalji PDF kao prilog
```

Prvi odgovor sadrži ID posla. Proces čita podatke pri izradi izveštaja, pa
izmene nastale nakon otvaranja stranice mogu uticati na rezultate u PDF-u.

1. **Generiši PDF** šalje `POST /admin/reports` sa praznim telom zahteva.
   Početni status je `queued`. Samo administrator koji je zatražio izveštaj
   može da proveri status posla ili preuzme PDF.
2. Dok je status `queued` ili `started`, stranica šalje `GET /admin/reports/{id}`
   svake tri sekunde, najduže 6 minuta i 30 sekundi. Kada automatske provere
   prestanu, izaberi **Proveri status** za isti posao. Obrada i dalje može
   da se završi.
3. Kada status postane `finished`, izaberi **Preuzmi PDF**. Pregledač šalje
   `GET /admin/reports/{id}/download`. Sačuvaj `izvestaj-o-ribolovu.pdf` ako
   želiš trajnu kopiju. Uporedi broj ulova, najčešću vrstu ribe i do pet
   najbolje ocenjenih autora sa podacima u aplikaciji.

Podrazumevano vreme čekanja u redu za izveštaje je najviše pet minuta.
Redis čuva PDF deset minuta od upisa, a završni status posla deset minuta
od završetka obrade. PDF zato može da istekne pre statusa.

| Problem | Kako postupiti |
| --- | --- |
| `409` pri preuzimanju | Proveri status posla. Preuzimanje je moguće tek kada se obrada završi. |
| `404` pri proveri statusa ili preuzimanju | Proveri nalog i ID posla. API vraća 404 za nepostojeće, istekle i tuđe poslove. Po potrebi generiši novi izveštaj. |
| `failed`, `canceled` ili `stopped` | Zatraži novi izveštaj. Ako se problem ponovi, proveri logove servisa Engine. |
| `503` pri slanju zahteva | Pre novog pokušaja proveri Redis, slobodna mesta u redu i rad dispečera. |

</details>

<details>
<summary>Lokalno pokretanje — Docker Compose i demo nalozi</summary>

Koristi Docker sa dodatkom Compose. Komande pokreći iz korenskog direktorijuma
repozitorijuma. Za demonstraciju koristi zasebnu bazu. Ako već imaš privatni
fajl `.env`, sačuvaj ga i uporedi njegove ključeve sa [šablonom](../.env.example).

```sh
cp -n .env.example .env
```

Pre pokretanja podesi `.env`. Ne deli taj fajl i ne menjaj izraze za adrese
na njegovom kraju. Compose iz prethodno zadatih vrednosti formira URL-ove
za povezivanje i adresu sa koje pregledač pristupa aplikaciji (origin).

| Podešavanja | Šta treba podesiti |
| --- | --- |
| `MYSQL_DATABASE`, `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_ROOT_PASSWORD`, `REDIS_PASSWORD` | Podesi naziv baze i pristupne podatke. Za lozinke aplikacionog korisnika baze i Redis servisa koristi nasumičan niz slova i cifara jer ih Compose direktno umeće u URL bez kodiranja. |
| `JWT_SECRET_KEY`, `JWT_COOKIE_SECURE` | Koristi stalan, nasumično generisan tajni ključ od najmanje 32 bajta. Za lokalni HTTP ostavi `false`, a za HTTPS koristi `true`. |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Unesi podatke za prijavu početnog administratora. |
| `APP_ENV=development`, `DEMO_SEED_ENABLED=true` | Engine pre pokretanja primenjuje migracije i učitava demo podatke. Demo režim prihvata i okruženja `test` i `demo`. |
| `AUTHOR_DEMO_PSWD`, `FISHER_DEMO_PSWD` | Za svaku grupu naloga zadaj lozinku od 8 do 128 znakova. |
| `DEMO_EMAIL_INBOX` | Pre uključivanja SMTP-a unesi adresu sandučeta kojem imaš pristup. Ako polje ostane prazno, poruke se šalju stvarnim primaocima. |

Za lokalno pokretanje zadrži `ENGINE_HOST=engine`, `DB_HOST=db` i
`REDIS_HOST=redis`. Na računaru je dostupan samo port kontejnera Client.
Proveri konfiguraciju bez ispisa poverljivih podataka, pa pokreni sva četiri
kontejnera.

```sh
docker compose --env-file .env config --quiet
docker compose up -d --build --wait
docker compose ps
```

Sa podrazumevanim podešavanjima otvori [Kraj Vode](http://127.0.0.1:8080).
Adresa u pregledaču mora se tačno poklopiti sa jednom od adresa navedenih
u `ALLOWED_ORIGINS`.

| Nalog | Stanje pri prvom učitavanju demo podataka |
| --- | --- |
| `ADMIN_EMAIL` | Koristi `ADMIN_PASSWORD` za pristup administraciji korisnika i izveštajima. |
| Od `author1@demo.example.test` do `author5@demo.example.test` | Lozinka je `AUTHOR_DEMO_PSWD`. Autor 1 je objavio lokaciju u Zemunu. Jelena Nikolić je prva na rang-listi. |
| Od `fisher1@demo.example.test` do `fisher10@demo.example.test` | Lozinka je `FISHER_DEMO_PSWD`. Ribolovci 1 i 3 čekaju odluku o zahtevu za ulogu autora. Ribolovcu 2 je zahtev odbijen, a ribolovac 10 nema ulove. |

[Demo podaci](../db/seed/demo/dataset.json) obuhvataju 20 lokacija, 25 ulova,
80 komentara, 133 ocene, 96 dodavanja u omiljene i 70 praćenja.
[Skripta za učitavanje](../db/seed/demo/seed_demo.py) pri pokretanju koristi
postojeće zapise i dodaje one koji nedostaju. Postojeće ocene i odluke ostaju
sačuvane. Promena grupne lozinke ažurira odgovarajuće naloge pri sledećem
učitavanju. Ne menjaj imejl adrese i vreme kreiranja demo naloga jer se po njima
prepoznaju postojeći nalozi. Za povratak na početno stanje koristi zasebnu bazu.

</details>

<details>
<summary>Baza podataka — inicijalizacija i nadogradnja bez demo podataka</summary>

Za ručno pokretanje migracija postavi `DEMO_SEED_ENABLED=false`. Postojeći
demo podaci ostaju u bazi. [Alembic migracije](../db/migrations/versions)
definišu šemu baze. Fajl [schema.sql](../db/schema.sql) služi za pregled šeme.

```sh
docker compose up -d --wait db redis
docker compose stop engine
docker compose build engine
docker compose run --rm --no-deps --entrypoint python engine -m alembic -c db/alembic.ini upgrade head
docker compose run --rm --no-deps --entrypoint python engine -m db.seed
docker compose up -d --build --wait
```

Modul `db.seed` kreira početni administratorski nalog i učitava kataloge
vrsta riba i oznaka. Ako administrator već postoji, zadržava lozinku i profil.
Ako podešena imejl adresa pripada korisniku sa drugom ulogom, učitavanje se
prekida. Za naredna pokretanja bez izmena koda ili šeme baze koristi
`docker compose up -d --wait`.

</details>

<details>
<summary>Nalozi i prava pristupa — šta može svaka uloga</summary>

| Uloga | Stranice i dostupne radnje |
| --- | --- |
| Posetilac | Registracija na `/register` i prijava na `/login`. Novi korisnik dobija ulogu ribolovca. |
| Svi prijavljeni korisnici | Pregled lokacija na `/locations` i `/locations/{id}`, prognoza na `/forecast`, rang-lista na `/authors/top`, profil autora na `/authors/{id}` i izmena ličnih podataka na `/profile`. |
| Ribolovac ili autor | Vođenje dnevnika na `/catches`, komentarisanje, praćenje, dodavanje u omiljene, ocenjivanje tuđih lokacija i upravljanje profilnom slikom. |
| Ribolovac | Podnošenje zahteva za ulogu autora u odeljku **Moj profil**. |
| Autor | Objavljivanje lokacija na `/locations/new`, izmena i brisanje sopstvenih lokacija. |
| Administrator | Pregled zahteva na `/admin/author-requests`, upravljanje nalozima na `/admin/users`, brisanje lokacija bez autora i pregled statistike na `/admin/statistics`. |

Engine na serveru proverava trenutnu ulogu korisnika i vlasništvo nad podacima.
Administratori ne mogu da menjaju tuđe lokacije niti da vode tuđi dnevnik ulova.

**Lični nalog.** Zahtev `POST /auth/register` prihvata `first_name`, `last_name`,
`email`, `birth_date` (YYYY-MM-DD), `gender`, `country`, `street`, `street_number`
(tekst) i `password`. Server uklanja razmake na početku i kraju imejl adrese
i pretvara je u mala slova. Adresa mora biti jedinstvena. Lozinka mora imati
8–128 znakova i ne sme se sastojati samo od razmaka. Razmaci se čuvaju.

Zahtev `GET /me` vraća privatni profil. Za izmenu podataka sa registracije,
osim lozinke, pošalji samo izmenjena polja kroz `PATCH /me`. Za promenu lozinke
koristi `POST /me/password` sa poljima `current_password` i `new_password`.
Za profilnu sliku `PUT /me/image` prihvata jedno polje `image` u formatu
`multipart/form-data`, a `DELETE /me/image` uklanja sliku. Putem
`GET /users/{id}/image` sliku mogu da vide vlasnik i administrator, a sliku
autora i svi ostali prijavljeni korisnici.

**Javni profil autora.** Izaberi ime autora da vidiš profilnu sliku, datum
pridruživanja, broj lokacija, ocenu, najteži ulov i objavljene lokacije.
Zahtev `GET /authors/{id}` radi i za autore van prvih 20 na rang-listi.
Odgovor ne sadrži privatne kontakt podatke niti identitet ribolovca koji je
ostvario rekordni ulov.

</details>

<details>
<summary>Lokacije i ulovi — API zahtevi, fotografije i rekordi</summary>

Broj stranice `page` počinje od 1. Veličina stranice `page_size` je obično 20,
a najviše 100. Odgovor sadrži polja `items`, `page`, `page_size` i `total`.

| Radnja | Zahtev |
| --- | --- |
| Pretraga ili pregled lokacije | `GET /locations?search=Zemun&water_type=Reka` ili `GET /locations/{id}` |
| Učitavanje kataloga za obrazac | `GET /fish-species` i `GET /tags` |
| Objavljivanje, izmena ili brisanje lokacije | `POST /locations`, `PATCH /locations/{id}`, `DELETE /locations/{id}` |
| Davanje ili izmena ocene | `PUT /locations/{id}/rating` sa telom `{"score": 4}`. Ocena je ceo broj od 1 do 5. |
| Omiljene i praćene lokacije | `PUT` ili `DELETE` na `/locations/{id}/favorite` ili `/locations/{id}/follow`. Za pregled koristi `GET` na `/me/favorites` ili `/me/following`. |
| Pregled ili dodavanje komentara | `GET` ili `POST /locations/{id}/comments`. Pri unosu pošalji `title`, `body` i opciono fotografiju. |
| Pregled dnevnika ili rekorda lokacije | `GET /me/catches` ili `GET /locations/{id}/catches/record` |
| Pregled ili unos ulova | `GET` ili `POST /locations/{id}/catches` |
| Izmena ili brisanje sopstvenog ulova | `PATCH` ili `DELETE /catches/{id}` |

**Lokacije.** Pretraga obuhvata naziv lokacije, tip vode i ciljne vrste riba.
Koordinate izaberi na mapi ili ih unesi sa decimalnim zarezom ili tačkom.
Za `target_species_ids` i `tag_codes` koristi vrednosti iz kataloga. Pri
objavljivanju lokacije fotografija je obavezna. Sva polja za savete o ribolovu
definiše [LocationSchema](../backend/api/locations.py). Polja koja izostaviš pri izmeni
ostaju nepromenjena. Postojeća fotografija se čuva dok ne pošalješ novu.

**Ulovi.** Unesi postojeći `species_id`, datum `caught_on` (YYYY-MM-DD),
težinu `weight_kg` (0,001–99.999,999 kg, do tri decimale) i dužinu `length_cm`
(0,01–99.999,99 cm, do dve decimale). Engine određuje vlasnika na osnovu sesije.
U dnevniku i na listi ulova lokacije prvo se prikazuju najnoviji ulovi, a za
isti datum prednost ima veći ID.

Rekord lokacije drži najteža riba. Ako više ulova ima istu težinu, prednost
ima najmanji ID ulova. Za rekord autora računaju se **ulovi svih ribolovaca na
lokacijama koje trenutno pripadaju tom autoru**, uključujući sačuvane anonimne
ulove. Ako na lokaciji nema ulova, vrednost rekorda je `null`.

**Fotografije.** Za ulov ili komentar bez slike pošalji JSON. Za slanje slike
uz lokaciju, komentar ili ulov koristi `multipart/form-data` sa JSON poljem
`data` i fajlom `image`. Engine dekodira i ponovo kodira JPEG, PNG ili WebP
slike do 5 MiB i 4096 × 4096 piksela. Ceo zahtev može imati najviše 6 MiB.
Pri izmeni ulova možeš da pošalješ `remove_image: true` ili novu sliku, ali ne
oboje. Fotografije se čitaju metodom `GET` na putanjama `/locations/{id}/image`,
`/comments/{id}/image` i `/catches/{id}/image`.

</details>

<details>
<summary>Rangiranje — redosled lokacija, autora i vrsta riba</summary>

- **Popularne lokacije** (`GET /locations/popular`). Ocenjene lokacije imaju
  prednost nad neocenjenim. Zatim se redom gledaju viša prosečna ocena, veći
  broj dodavanja u omiljene i manji ID lokacije. Redis kešira do 20 ID-jeva.
  MySQL daje aktuelne podatke o lokacijama i podatke o tome koje lokacije
  korisnik prati i koje je dodao u omiljene.
- **Najbolje ocenjeni autori** (`GET /authors/top`). Prvo se računa prosek za
  svaku ocenjenu lokaciju, a zatim prosek tih vrednosti sa jednakim težinama.
  Ako jedna lokacija ima ocenu 5, a druga ocene 2, 3 i 4, ocena autora je
  **(5 + 3) / 2 = 4**. Neocenjene lokacije se izostavljaju. Pri istoj oceni
  prednost ima autor sa više ocenjenih lokacija, a zatim autor sa manjim
  ID-jem. Lista sadrži do 20 autora. Za javne profile i PDF izveštaje koristi se
  isti obračun direktno nad podacima iz MySQL baze.
- **Najčešće ulovljena vrsta ribe.** Broje se ulovi po vrsti. Ako je broj isti,
  vrste se poređaju po nazivu, a zatim po ID-ju, rastuće. Ako nema ulova,
  statistika prikazuje **Nema podataka**.

Svaka rang-lista ima svoj broj verzije u Redis kešu. Nakon potvrđene promene
lokacije ili ocene, izmene imena ili slike autora, odobrenja zahteva za ulogu
autora ili brisanja korisnika, Engine povećava obe verzije. Dodavanje u omiljene
ili uklanjanje iz njih menja samo verziju rang-liste lokacija. Ulovi, komentari
i praćenje ne utiču na rang-liste.

Stari unosi podrazumevano ističu posle pet minuta (`RANKING_CACHE_TTL=300`).
Tako se ograničava vreme prikazivanja stare rang-liste ako promena verzije ne
uspe. Ako keš rang-lista nije dostupan, servis može direktno da čita podatke iz
MySQL baze. Za prijavu i proveru sesija Redis je i dalje neophodan.

</details>

<details>
<summary>Prognoza — dnevna merenja, formula za ocenu i obrada grešaka</summary>

[Modul za obradu podataka sa servisa Open-Meteo](../backend/infra/weather/open_meteo.py)
grupiše satna merenja po lokalnom datumu i uzima u obzir prelazak na letnje
i zimsko računanje vremena. Za dnevnu ocenu potrebna su ispravna merenja za
najmanje 75% očekivanih sati tog dana. Za ostale dane aplikacija prikazuje
da podaci nisu dostupni.

[Funkcija za ocenjivanje](../backend/domain/weather.py) najveću težinu daje
temperaturi (40%), zatim vetru (35%) i stabilnosti pritiska (25%). Višu ocenu
dobijaju dani sa umerenom temperaturom, slabim vetrom i malim promenama
pritiska. Ocena opisuje povoljnost vremenskih uslova za ribolov. Na osnovu
nje se ne može predvideti da li će ribolovac nešto uloviti.

| Ulaz | Dnevno merenje | Uslov za maksimalan broj poena |
| --- | --- | --- |
| `t` | Srednja temperatura vazduha u °C | 15–25 °C |
| `v` | Najveća brzina vetra u km/h | Do 10 km/h |
| `p` | Razlika između najvišeg i najnižeg pritiska u hPa | Do 3 hPa |

```text
T = max(0, 100 - 6 * max(15 - t, 0, t - 25) - 2 * max(5 - t, 0, t - 35))
W = max(0, 100 - 10 * max(0, v - 10))
P = max(0, min(100, 100 * (8 - p) / 5))
score = min(100, 0.40 * T + 0.35 * W + 0.25 * P)
```

Ocena ispod 40 znači **nepovoljno**, od 40 do ispod 70 **umereno povoljno**,
a od 70 do 100 **povoljno**. Na primer, pri temperaturi od 20 °C, brzini vetra
od 15 km/h i rasponu pritiska od 3 hPa, ocena je `40 + 17.5 + 25 = 82.5`.
Vetar najviše umanjuje ocenu.

**Keširanje i ponovni pokušaji.** Redis ključevi sadrže ID lokacije i broj
verzije za prognozu. Promena koordinata povećava taj broj u MySQL bazi.
Kratkotrajno zaključavanje i čuvanje ID-ja posla sprečavaju da se za istu
verziju zakaže više osvežavanja odjednom. Proces proverava verziju i ID posla
pre i posle preuzimanja podataka kako stariji posao ne bi prepisao noviji rezultat.

- Prognoza se smatra svežom 30 minuta (`WEATHER_FRESH_TTL`). Poslednji uspešan
  rezultat čuva se do 48 sati od upisa (`WEATHER_STALE_TTL`). Ako osvežavanje
  ne uspe, prethodni rezultat ostaje sačuvan, a novi pokušaj se obično odlaže
  za 30 sekundi.
- Podrazumevani rok za povezivanje je 2 sekunde, za čitanje 5 sekundi, a za
  ceo odgovor 20 sekundi. Nakon tri uzastopne greške servisa, zaštitni mehanizam
  (circuit breaker) obustavlja pozive na 60 sekundi. Nakon toga se šalje probni zahtev.
  Ako uspe, pozivi se nastavljaju. Ako ne uspe, sledi nova pauza.
- Pri promeni rokova za pozadinske poslove podesi `WEATHER_JOB_POINTER_TTL`
  tako da pokrije rezervaciju, čekanje u redu, izvršavanje i oslobađanje resursa.
  Tačne granice su u [proverama konfiguracije](../backend/bootstrap/config.py).

</details>

<details>
<summary>Zahtevi za ulogu autora, obaveštenja u realnom vremenu i slanje imejlova</summary>

1. Ribolovac šalje `POST /me/author-requests` sa telom `{}`. U jednom trenutku
   može imati samo jedan zahtev na čekanju. Ribolovci i autori pregledaju
   istoriju svojih zahteva putem `GET /me/author-requests`.
2. Nakon potvrde transakcije, događaj `role_request.created` obaveštava povezane
   administratore. Stranica `/admin/author-requests` učitava listu pomoću zahteva
   `GET /admin/author-requests` i filtrira je po polju `status` (`pending`,
   `approved` ili `rejected`).
3. Administrator šalje `POST /admin/author-requests/{id}/decision` sa telom
   `{"decision":"approved"}` ili `{"decision":"rejected","reason":"..."}`.
   Za odbijanje je obavezno obrazloženje od 1 do 1000 znakova nakon uklanjanja
   početnih i završnih razmaka. Ponovno odlučivanje o istom zahtevu vraća `409`.
   Pri odobrenju se odluka i nova uloga čuvaju u istoj transakciji. Osvežavanjem
   profila učitava se nova uloga preko `/me`. Nakon odbijanja ribolovac može da
   podnese novi zahtev.

Posle odluke Engine stavlja u red imejl za podnosioca zahteva, a posle komentara
imejl za autora lokacije. Odgovor pri unosu komentara sadrži `email_expected`
po kojem se vidi da li lokacija ima autora kome treba poslati poruku.
Obe operacije vraćaju `email_queued`. Vrednost `true` potvrđuje da je Redis
prihvatio posao. Pozadinski proces zatim čita podatke o primaocu i sadržaj
iz MySQL baze i šalje poruku preko SMTP-a. Ako isporuka ne uspe, odluka ili
komentar ostaju sačuvani.

**Za demonstraciju slanja imejla** podesi `SMTP_USERNAME` i `SMTP_PASSWORD`
na računaru na kojem radi Engine. Za Gmail koristi adresu i
[lozinku za aplikaciju](https://support.google.com/mail/answer/185833) uz
`SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587` i `SMTP_SECURITY=starttls`.
Za implicitni TLS koristi `ssl`. Ako je `SMTP_FROM` prazan, kao adresa pošiljaoca
koristi se korisničko ime. Ako ne šalješ imejlove, korisničko ime i lozinku
možeš ostaviti prazne.

Kada je uključeno učitavanje demo podataka, podešena adresa `DEMO_EMAIL_INBOX`
prima **sve** odlazne poruke, uključujući poruke za tek registrovane
korisnike. Prvobitna adresa primaoca ostaje u zaglavlju `To`.
Objavi komentar i proveri prijem poruke u podešenom sandučetu.

</details>

<details>
<summary>Administratorsko brisanje naloga — šta se čuva, a šta briše u svakom režimu</summary>

Za demonstraciju koristi naloge namenjene testiranju. Zahtev `GET /admin/users`
prihvata filter `role`. Liste korisnika i zahteva za ulogu autora prikazuju do
50 stavki po stranici. Administrator ne može da obriše sopstveni nalog niti nalog
poslednjeg administratora.

Zahtev `DELETE /admin/users/{id}?mode=account_only` mora imati izričito zadat
režim i prazno telo. U oba režima brišu se nalog, profilna slika, istorija
zahteva, ocene i korisnikove liste omiljenih i praćenih lokacija. Stare sesije gube pristup.

| Režim | Šta se dešava sa objavljenim sadržajem |
| --- | --- |
| `account_only` | Lokacije, ulovi, komentari i njihove fotografije ostaju sačuvani bez veze sa vlasnikom. Kod lokacija bez autora piše **Obrisani korisnik**. Niko ne može da ih menja. Može ih obrisati samo administrator. |
| `with_resources` | Dodatno se brišu korisnikovi ulovi, komentari i lokacije. Brisanjem lokacije uklanjaju se i **ulovi i komentari drugih korisnika na toj lokaciji**, zajedno sa fotografijama. |

Ako ishod brisanja nije jasan, izaberi **Proveri listu korisnika** pre nego
što ponovo odabereš nalog. Zatvaranje pregledača ne može poništiti brisanje
koje je već potvrđeno u bazi.

</details>

<details>
<summary>Autentifikacija — kolačići, provera zahteva i istek sesije</summary>

Pri zahtevu `POST /auth/login` Engine pronalazi nalog po imejl adresi i proverava
lozinku pomoću sačuvane heš vrednosti dobijene algoritmom scrypt. Vraća podatke
o identitetu korisnika i smešta potpisane tokene (JWT) u HttpOnly kolačiće.
Pristupni token važi najviše 15 minuta. Zahtev `POST /auth/refresh` obnavlja
pristup u okviru sesije koja traje sedam dana od prijave. Tako korisnik može
ostati prijavljen iako pristupni token kratko važi.

Za svaki zaštićeni zahtev Engine proverava sesiju u Redis servisu, a nalog,
trenutnu ulogu i `auth_version` u MySQL bazi. Zahtev `POST /auth/logout` opoziva
trenutnu sesiju. Promena lozinke povećava `auth_version`, pa **sve** prethodne
sesije prestaju da važe. Ako obavezna provera identiteta ne uspe, Engine
odbija pristup.

- **Zahtevi iz pregledača.** U `ALLOWED_ORIGINS` unesi tačne adrese aplikacije,
  uključujući protokol i port. Za zaštićene zahteve koji menjaju podatke kopiraj
  vrednost kolačića `csrf_access_token` u zaglavlje `X-CSRF-TOKEN` radi zaštite
  od falsifikovanih zahteva sa drugih sajtova. Za obnovu pristupa i odjavu
  koristi `csrf_refresh_token`.
- **Ograničenja pokušaja.** Tri neuspešne prijave sa istom imejl adresom za
  15 minuta blokiraju prijavu za tu adresu na 15 minuta. Prijava i registracija
  imaju zasebna ograničenja od po 30 pokušaja u minuti po izvornoj IP adresi.
  Za promenu lozinke važi posebno ograničenje po nalogu. Posle odgovora `429`
  sačekaj vreme navedeno u zaglavlju `Retry-After`.
- **WebSocket veze.** Pri povezivanju Engine proverava origin i pristupni
  kolačić. Identitet ponovo proverava pre slanja poruke i periodično,
  podrazumevano svakih 30 sekundi. Nakon isteka tokena klijent može da obnovi
  pristup i ponovo se poveže. Podrazumevano je dozvoljeno osam WebSocket veza
  uz 24 Gunicorn niti.
- **Oporavak posle greške.** Zajednički [API klijent](../frontend/src/shared/api/client.ts)
  objedinjuje istovremene zahteve za obnovu pristupa. Zahtev za upis ponavlja
  najviše jednom, samo ako je zahtev izričito odbijen pri proveri autentifikacije
  pre izvršavanja. Posle mrežne greške ili nejasnog odgovora proveri trenutno
  stanje pre ponovnog slanja.

</details>

<details>
<summary>Pokretanje u lokalnoj mreži na tri računara — Data, Engine i Client</summary>

Na svakom računaru napravi zaseban privatni `.env` prema šablonu. IP adrese
iz primera zameni privatnim adresama računara. Podesi zaštitni zid koji uzima
u obzir Docker mrežna pravila tako da samo Engine može da pristupi servisima
MySQL i Redis, a samo Client servisu Engine. Pregledači se povezuju na Client.
Pre pokretanja na svakom računaru proveri konfiguraciju komandom
`docker compose -f FILE config --quiet`. Umesto `FILE` navedi odgovarajući
Compose fajl.

**1. Data — 192.168.1.30**

Podesi `DATA_BIND_IP=192.168.1.30` i pristupne podatke za MySQL i Redis.

```sh
docker compose -f compose.data.yaml up -d --wait
```

**2. Engine — 192.168.1.20**

Koristi isti naziv baze, aplikacionog korisnika, njegovu lozinku i lozinku
za Redis kao na računaru Data. Na računaru Engine podesi JWT ključ, podatke za
prijavu administratora, demo režim i slanje imejlova po potrebi.
Lozinka za root nalog baze ostaje na računaru Data.

```dotenv
CLIENT_HOST=192.168.1.10
ENGINE_BIND_IP=192.168.1.20
DB_HOST=192.168.1.30
REDIS_HOST=${DB_HOST}
```

Nginx zamenjuje vrednost zaglavlja `X-Forwarded-For`. Engine mu veruje samo
ako zahtev neposredno dolazi sa adrese navedene u `AUTH_TRUSTED_PROXY_CIDRS`.
Unesi adresu sa koje Engine prima zahteve Nginx servera nakon
rutiranja kroz Docker mrežu, na primer `192.168.1.10/32` ako je ta adresa
potvrđena. Ako više izvora deli adresu ili ona nije potvrđena, ostavi polje
prazno. U tom slučaju svi korisnici iza istog proxy servera dele ograničenja
po IP adresi.

Ako je uključeno automatsko učitavanje demo podataka, pokreni **samo poslednju
komandu**. U suprotnom pokreni svih pet redom.

```sh
docker compose -f compose.app.yaml stop engine
docker compose -f compose.app.yaml build engine
docker compose -f compose.app.yaml run --rm --no-deps --entrypoint python engine -m alembic -c db/alembic.ini upgrade head
docker compose -f compose.app.yaml run --rm --no-deps --entrypoint python engine -m db.seed
docker compose -f compose.app.yaml up -d --build --wait
```

**3. Client — 192.168.1.10**

Podesi `CLIENT_HOST=192.168.1.10` i `ENGINE_HOST=192.168.1.20`.

```sh
docker compose -f compose.client.yaml up -d --build
```

Otvori `http://192.168.1.10:8080`. Ako menjaš objavljene portove, uskladi
`CLIENT_PORT` i `ENGINE_PORT` na računarima Client i Engine, a `DB_PORT` i
`REDIS_PORT` na računarima Engine i Data. U ovoj postavci portovi unutar
kontejnera ostaju 80 za Nginx, 8000 za Engine, 3306 za MySQL i 6379 za Redis.

</details>

<details>
<summary>Razvoj — gde se menja kod i kako se pokreće Vite</summary>

Za izradu Docker slika koriste se Python 3.13.18, Pipenv 2025.0.4 i Node 24.
Koristi iste verzije za lokalni razvoj.

| Šta menjaš | Odakle da počneš |
| --- | --- |
| Stranice, obrasci i stanje aplikacije u pregledaču | [Funkcionalnosti u React aplikaciji](../frontend/src/features), [App.tsx](../frontend/src/App.tsx), [zajednički API klijent](../frontend/src/shared/api/client.ts) |
| Rute, validacija i odgovori | [Flask moduli za grupisanje ruta (Blueprint)](../backend/api) |
| Poslovna pravila i transakcije | [Domen](../backend/domain) i [servisi](../backend/services). Obrazac Unit of Work grupiše upise koji moraju zajedno da se potvrde ili ponište. |
| SQLAlchemy, Redis, slike, prognoza i imejl | [Infrastrukturni adapteri](../backend/infra) |
| Povezivanje komponenti i pozadinska obrada | [Povezivanje komponenti aplikacije](../backend/bootstrap/app.py), [pokretanje servisa Engine](../backend/bootstrap/engine.py) i [obrada poslova](../backend/worker) |
| Podrazumevane vrednosti i vremenska ograničenja | [Podešavanja servisa Engine](../backend/bootstrap/config.py), [podešavanja klijenta](../frontend/src/app/config.ts) i [podešavanja prognoze](../frontend/src/features/forecast/forecastConfig.ts) |

Za zahteve koji traže autentifikaciju koristi zajednički API klijent.
Identifikatore resursa čuvaj kao tekst sastavljen od decimalnih cifara. Odgovori API-ja
pri grešci sadrže `error.code`, `error.message` i `request_id`. Pri odgovoru
`422` proveri `error.fields` za detalje o neispravnim poljima.

Ako koristiš Vite uz lokalnu Docker postavku, ostavi Client pokrenut.
U fajlu `.env` koji koristi Engine dodaj adresu Vite servera uz postojeću adresu
klijenta, na primer `ALLOWED_ORIGINS=http://127.0.0.1:8080,http://localhost:5173`.
Primeni izmenu i usmeri Vite proxy za `/api` i `/ws` na Nginx.

```sh
docker compose up -d --wait
npm --prefix frontend ci
API_PROXY_TARGET=http://127.0.0.1:8080 npm --prefix frontend run dev
```

Ako Vite koristi drugi port, unesi stvarnu adresu. [Podrazumevana adresa za Vite](../frontend/vite.config.ts)
je `http://127.0.0.1:8000` i zahteva da Engine bude direktno dostupan sa računara.
Lokalna Compose konfiguracija izlaže samo Nginx.

</details>

<details>
<summary>Provera rada — pokretanje testova i rešavanje problema tokom demonstracije</summary>

Pokreni [skriptu za testiranje](../scripts/test.sh) iz korenskog direktorijuma
repozitorijuma. Potrebni su Bash, Docker Compose i Buildx. Skripta pravi
izolovan Compose projekat i privremene test podatke. Za pokretanje samo jedne
grupe testova dodaj na kraj komande `backend`, `database` ili `frontend`.

```sh
bash scripts/test.sh
```

Ako su zavisnosti klijenta instalirane, frontend možeš proveriti zasebno.

```sh
npm --prefix frontend test
npm --prefix frontend run lint
npm --prefix frontend run build
```

Za direktno pokretanje integracionih testova koristi isključivo privremene
MySQL i Redis instance namenjene testiranju (`TEST_DATABASE_URL` i
`TEST_REDIS_URL`). Testovi za imejl koriste lokalni TLS server. Stvarnu isporuku
preko SMTP-a i rad sa servisom Open-Meteo proveri zasebno.

| Problem | Šta proveriti |
| --- | --- |
| Engine ima status `unhealthy` | Lokalno pokreni `docker compose ps` i `docker compose logs --tail=100 engine`. Proveri greške pri migracijama, MySQL, Redis i dispečer. Provera zahteva uspešan odgovor sa interne putanje `/health/ready` i signal da dispečer radi (heartbeat), ne stariji od 5 sekundi dok čeka ili 60 sekundi dok obrađuje posao. |
| Prijava ili upis vraća `403` | Uporedi origin pregledača sa `ALLOWED_ORIGINS`. Proveri atribut Secure na kolačićima i odgovarajuće CSRF zaglavlje. |
| Nema obaveštenja o ulovu | Proveri da li koristiš različite naloge, da li primalac prati lokaciju i da li je veza `/ws` preko Nginx servera otvorena. Uporedi sa nalogom koji ne prati lokaciju. Osveži listu i proveri da li je ulov sačuvan. |
| Prognoza ili PDF dugo čeka na obradu | Proveri logove dispečera, Redis i čekanje u redovima. Dugotrajan posao može odložiti sledeći. Za prognozu je potreban i pristup servisu Open-Meteo. |
| Imejl je stavljen u red, ali nije stigao | Proveri logove pozadinskog procesa, SMTP podešavanja i demo sanduče. To što je SMTP server prihvatio poruku ne potvrđuje da je ona stigla primaocu. |

Na probi u lokalnoj mreži ponovi sva tri scenarija preko računara Client,
proveri dozvoljene i blokirane mrežne pristupe i potvrdi da drugi administrator
ne može da preuzme izveštaj prvog. Za proveru brisanja koristi test naloge.

</details>
