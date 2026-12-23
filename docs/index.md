---
layout: home

hero:
  name: Tor Session Manager
  text: Sesiones Tor y rotación de circuitos desde Python
  tagline: Una librería liviana para rotar la IP de salida, elegir el exit, medir circuitos y detectar bloqueos, con clientes sync y async.
  actions:
    - theme: brand
      text: Inicio rápido
      link: /inicio-rapido
    - theme: alt
      text: Instalación
      link: /instalacion
    - theme: alt
      text: GitHub
      link: https://github.com/PabloAlaniz/tor-session-manager

features:
  - title: Rotación que se verifica
    details: "<code>rotate()</code> pide una identidad nueva y descarta conexiones y cookies; <code>wait_for_new_ip()</code> insiste hasta ver otra IP."
    link: /guias/cliente
  - title: Elegir por dónde salir
    details: Exit por país o por relay, pool de circuitos aislados y selección del más rápido.
    link: /guias/nodo-de-salida
  - title: Bloqueos del destino
    details: Detecta challenges y respuestas de bloqueo, y reintenta por otro exit.
    link: /guias/bloqueos
  - title: Async
    details: "<code>TorClientAsync</code> para scraping concurrente sobre httpx, con el control de Tor en asyncio."
    link: /guias/async
  - title: Bajo censura
    details: Bridges y pluggable transports (obfs4, snowflake, meek, webtunnel) con un Tor lanzado por la librería.
    link: /guias/bridges
  - title: Todo por Tor
    details: DNS resuelto dentro de Tor, sin fallback directo y sin que las variables de entorno cambien la ruta.
    link: /enrutamiento
---

## Para qué sirve

La librería está pensada para usos **legítimos**:

- **Web scraping ético**: rotar IPs respetando rate limits, sobre datos a los que tenés autorización para acceder.
- **Investigación de seguridad**: probar cómo responden tus aplicaciones a requests desde distintas ubicaciones.
- **Testing de privacidad**: QA de aplicaciones enfocadas en privacidad y de sistemas de detección de VPN o proxy.
- **Investigación académica**: estudiar comportamiento de redes, patrones de censura o la red Tor.
- **Penetration testing**: evaluaciones de seguridad autorizadas que necesitan rotación de IP.

::: warning Aviso de responsabilidad
Respetá siempre `robots.txt`, los términos de servicio y los rate limits. Esta herramienta es solo
para uso legítimo. El autor no se responsabiliza por el mal uso.
:::
