# Changelog

## [2.1.0](https://github.com/PabloAlaniz/tor-session-manager/compare/v2.0.0...v2.1.0) (2026-12-29)


### Features

* el cliente async iguala al sync, cierre explícito y pool medido en paralelo ([#29](https://github.com/PabloAlaniz/tor-session-manager/issues/29)) ([530d12b](https://github.com/PabloAlaniz/tor-session-manager/commit/530d12bde4a2a284c36803bdc00000552f7aaa6a))
* host y socket Unix configurables, circuito activo real y exits que se restauran ([#30](https://github.com/PabloAlaniz/tor-session-manager/issues/30)) ([41e096b](https://github.com/PabloAlaniz/tor-session-manager/commit/41e096b2cc198ecf60f1cc50c33b4899d4a66de5))


### Documentation

* badge de OpenSSF Best Practices en el README ([#37](https://github.com/PabloAlaniz/tor-session-manager/issues/37)) ([b65859f](https://github.com/PabloAlaniz/tor-session-manager/commit/b65859f21e43d27c10aab97a0f1ec87fee31f5ec))
* configurar Tor, garantías y límites, puerto de control directo y migración completa ([#26](https://github.com/PabloAlaniz/tor-session-manager/issues/26)) ([ed93bc9](https://github.com/PabloAlaniz/tor-session-manager/commit/ed93bc9d221eac8af79bcd6105e7ea443815f844))
* ejemplos listos para correr, Tor en Docker Compose y página de arquitectura ([#31](https://github.com/PabloAlaniz/tor-session-manager/issues/31)) ([c13e730](https://github.com/PabloAlaniz/tor-session-manager/commit/c13e73028c330d47afa9cee63cc75fd53872f546))
* sitio de documentación y README breve ([#24](https://github.com/PabloAlaniz/tor-session-manager/issues/24)) ([f381456](https://github.com/PabloAlaniz/tor-session-manager/commit/f3814562f6ee3eba4430d6470b91faca5df4a980))
* sitio y README también en inglés ([#38](https://github.com/PabloAlaniz/tor-session-manager/issues/38)) ([6f9ee4b](https://github.com/PabloAlaniz/tor-session-manager/commit/6f9ee4b9afc288c8df6e950e78cc894b917ceb53))

## [2.0.0](https://github.com/PabloAlaniz/tor-session-manager/compare/v1.11.0...v2.0.0) (2026-12-23)


### ⚠ BREAKING CHANGES

* errores coherentes para el puerto de control, el lanzamiento de Tor y los requests ([#20](https://github.com/PabloAlaniz/tor-session-manager/issues/20))
* httpx, controlador propio del puerto de control y Python 3.11+ ([#17](https://github.com/PabloAlaniz/tor-session-manager/issues/17))

### Features

* errores coherentes para el puerto de control, el lanzamiento de Tor y los requests ([#20](https://github.com/PabloAlaniz/tor-session-manager/issues/20)) ([8042f66](https://github.com/PabloAlaniz/tor-session-manager/commit/8042f66feb0dc062a173a18c6899c4e304902b0e))
* httpx, controlador propio del puerto de control y Python 3.11+ ([#17](https://github.com/PabloAlaniz/tor-session-manager/issues/17)) ([39012ff](https://github.com/PabloAlaniz/tor-session-manager/commit/39012ff8681ce6d2b5adda87f4adf91d93d7a515))


### Bug Fixes

* endurecer la autenticación del puerto de control, el aislamiento del pool y la validación de entradas ([#21](https://github.com/PabloAlaniz/tor-session-manager/issues/21)) ([ecdc649](https://github.com/PabloAlaniz/tor-session-manager/commit/ecdc6498757181b6358942c1903f08005bd76217))
* rotar descarta las conexiones abiertas y las cookies ([#19](https://github.com/PabloAlaniz/tor-session-manager/issues/19)) ([9515533](https://github.com/PabloAlaniz/tor-session-manager/commit/9515533c9f5fb04029abb0b44fbec56da2c31482))

## [1.11.0](https://github.com/PabloAlaniz/tor-session-manager/compare/v1.10.0...v1.11.0) (2026-12-17)


### Features

* soportar Python 3.10–3.14 y migrar a uv + ruff (quita 3.9) ([#8](https://github.com/PabloAlaniz/tor-session-manager/issues/8)) ([8f7a6a9](https://github.com/PabloAlaniz/tor-session-manager/commit/8f7a6a982e947c0ef39fdd326334a4cba49d01a2))


### Documentation

* borrar FODA y sumar archivos de repo ([#12](https://github.com/PabloAlaniz/tor-session-manager/issues/12)) ([1500329](https://github.com/PabloAlaniz/tor-session-manager/commit/15003297e21817cf2aa968ddac91c957793b5c05))
* community standards en español ([#7](https://github.com/PabloAlaniz/tor-session-manager/issues/7)) ([87203f6](https://github.com/PabloAlaniz/tor-session-manager/commit/87203f628acfb9666da7be08080753f962be650f))
* un solo ROADMAP en la raíz con lo hecho y las ideas ([#16](https://github.com/PabloAlaniz/tor-session-manager/issues/16)) ([24b3b0c](https://github.com/PabloAlaniz/tor-session-manager/commit/24b3b0ccbbd29082a3383406ed4c00f5b8a36dbf))
