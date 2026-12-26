# Fishing Locations and Catch Sharing Platform

A distributed web application designed for anglers to discover, share, and explore fishing locations, record their catches, and interact with the fishing community.

## Project Information

| Item          | Details                                        |
| ------------- | ---------------------------------------------- |
| Course        | Distributed Computer Systems (DRS)             |
| Academic Year | 2026/2027                                      |
| Team          | Team 3                                         |
| Project Topic | Fishing Locations and Catch Sharing Platform   |
| Status        | In Development                                 |
| Documentation | [Project Documentation](docs/Documentation.md) |

## Team Members

| Student ID | First Name | Last Name  |
| ---------- | ---------- | ---------- |
| PR 18/2023 | Veljko     | Spasić     |
| PR 30/2023 | Sara       | Pavlović   |
| PR 32/2023 | Pavle      | Stanković  |
| PR 10/2023 | Nikola     | Krsmanović |

## Project Overview

The project aims to develop a distributed application that enables users to share fishing locations and catches, explore fishing opportunities, and evaluate fishing conditions based on meteorological data.

The system consists of a web client, an application engine, a relational database, and a Redis instance. The Engine runs the API and dispatches background jobs to separate Python processes inside its container.

## Main Features

- User registration, authentication, and role-based authorization.
- Fishing location publishing and management.
- Location ratings, comments, favorites, and following.
- Personal catch logs and record catches.
- Weather forecasts and fishing suitability assessment.
- Real-time notifications and email communication.
- Popular fishing locations and top-ranked authors.
- Administrative user management, statistics, and PDF reports.
- Distributed processing, caching, and fault-tolerant external service integration.

## Technology Stack

| Component               | Technologies                             |
| ----------------------- | ---------------------------------------- |
| Frontend                | React, TypeScript, Vite, Material UI     |
| Backend                 | Python 3.9, Flask, SQLAlchemy            |
| Database                | MySQL                                    |
| Caching                 | Redis                                    |
| Background Processing   | Redis Queue (RQ), Python multiprocessing |
| Real-Time Communication | WebSocket, Redis Pub/Sub                 |
| External Services       | Open-Meteo, SMTP                         |
| Infrastructure          | Docker, Docker Compose, Nginx            |
| Continuous Integration  | GitHub Actions                           |

## Architecture

The application follows Clean Architecture and SOLID principles, with a modular backend, an independent frontend, and containerized infrastructure supporting deployment across multiple machines.

For further technical details, see the [Project Documentation](docs/Documentation.md).
