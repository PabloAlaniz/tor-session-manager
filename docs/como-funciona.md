# Cómo funciona

Esta librería actúa como un puente entre tu código Python y la red Tor:

```
Tu código  →  TorClient  →  Tor Proxy (SOCKS5)  →  Internet
                   ↕
            Controlador Tor
           (rotación de circuitos)
```

## Componentes

1. **Proxy SOCKS5** (puerto 9050): Tu tráfico HTTP/HTTPS pasa por acá para salir a través de Tor
2. **Puerto de Control** (puerto 9051): Permite enviar comandos a Tor (como rotar circuitos)
3. **TorClient**: Maneja la autenticación y envía señales al controlador, con el cliente de
   control propio de `tor_session_manager.control`

## Flujo de Rotación

1. Se envía señal `NEWNYM` al puerto de control de Tor
2. Tor usa circuitos nuevos, con otros nodos relay, para las conexiones nuevas
3. El cliente descarta su sesión HTTP y abre una nueva: las conexiones que seguían abiertas
   quedarían en el circuito anterior, y las cookies vincularían la identidad nueva con la vieja
4. Se espera `rotate_delay` segundos (por defecto 2s) para que el circuito se establezca
5. Las próximas requests usarán el nuevo circuito → nueva IP de salida

Si usás tu propio cliente HTTP con `client.proxy_url`, cerralo y creá uno nuevo después de rotar:
`NEWNYM` no afecta a las conexiones que ya están abiertas.

## Limitaciones

- **Rate limits de Tor**: Tor atiende como mucho un `NEWNYM` cada 10 segundos. Si llamás a `rotate()`
  antes, espera lo que falte para que la rotación tenga efecto
- **Velocidad**: Tor es más lento que una conexión directa (3+ saltos en la red)
- **Misma IP posible**: Ocasionalmente podés obtener la misma IP después de rotar (aunque es poco probable)
