# Platforma za razmenu ribolovnih lokacija i ulova

Distribuirana veb aplikacija u kojoj ribolovci mogu da pronađu, istraže i podele ribolovne lokacije, zabeleže ulove i razmenjuju iskustva sa drugim ribolovcima.

## Podaci o projektu

| Stavka        | Podaci                                           |
| ------------- | ------------------------------------------------ |
| Predmet       | Distribuirani računarski sistemi (DRS)            |
| Školska godina | 2026/2027                                       |
| Tim           | Tim 3                                            |
| Tema projekta | Platforma za razmenu ribolovnih lokacija i ulova |
| Status        | U razvoju                                        |
| Dokumentacija | [Dokumentacija projekta](docs/Documentation.md)  |

## Članovi tima

| Broj indeksa | Ime    | Prezime    |
| ------------ | ------ | ---------- |
| PR 18/2023   | Veljko | Spasić     |
| PR 30/2023   | Sara   | Pavlović   |
| PR 32/2023   | Pavle  | Stanković  |
| PR 10/2023   | Nikola | Krsmanović |

## Pregled projekta

Cilj projekta je razvoj distribuirane aplikacije koja korisnicima omogućava da dele ribolovne lokacije i ulove, istražuju gde mogu da pecaju i na osnovu meteoroloških podataka procene uslove za ribolov.

Sistem čine veb klijent, aplikacioni servis Engine, relaciona baza podataka i Redis. Engine obrađuje API zahteve i raspoređuje pozadinske poslove na zasebne Python procese unutar svog kontejnera.

## Glavne funkcionalnosti

- Registracija korisnika, autentifikacija i dodela prava pristupa na osnovu uloga.
- Objavljivanje ribolovnih lokacija i upravljanje njima.
- Ocenjivanje, komentarisanje, dodavanje lokacija u omiljene i praćenje lokacija.
- Lični dnevnik ulova i pregled rekordnih ulova.
- Vremenska prognoza i procena povoljnosti uslova za ribolov.
- Obaveštenja u realnom vremenu i komunikacija imejlom.
- Pregled popularnih lokacija i najbolje ocenjenih autora.
- Administracija korisničkih naloga, statistika i PDF izveštaji.
- Distribuirana obrada, keširanje i otpornost na otkaze spoljnih servisa.

## Korišćene tehnologije

| Komponenta                      | Tehnologije                              |
| ------------------------------- | ---------------------------------------- |
| Frontend                        | React, TypeScript, Vite, Material UI      |
| Backend                         | Python 3.13.18, Flask, SQLAlchemy         |
| Baza podataka                   | MySQL                                    |
| Keširanje                       | Redis                                    |
| Obrada pozadinskih poslova       | Redis Queue (RQ), Python multiprocessing |
| Komunikacija u realnom vremenu   | WebSocket, Redis Pub/Sub                 |
| Spoljni servisi                 | Open-Meteo, SMTP                         |
| Infrastruktura                  | Docker, Docker Compose, Nginx            |
| Kontinuirana integracija (CI)   | GitHub Actions                           |

## Arhitektura

Aplikacija prati principe Clean Architecture i SOLID. Backend je modularan, frontend je nezavisan, a kontejneri omogućavaju da se sistem pokrene na više računara.

Više tehničkih detalja nalazi se u [dokumentaciji projekta](docs/Documentation.md).
