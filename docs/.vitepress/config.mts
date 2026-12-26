import { defineConfig } from 'vitepress';

const GITHUB = 'https://github.com/PabloAlaniz/tor-session-manager';

// La referencia de la API se genera desde los docstrings (`npm run docs:api`), una página por
// módulo. La lista es la misma que usa `tools/gen_api.py`.
const API_MODULES = [
  'tor_session_manager',
  'tor_session_manager.control',
  'tor_session_manager.exceptions',
];

export default defineConfig({
  lang: 'es',
  title: 'Tor Session Manager',
  description: 'Librería Python para gestionar sesiones Tor y rotar circuitos programáticamente',
  base: '/tor-session-manager/',
  cleanUrls: true,
  lastUpdated: true,
  // Un enlace a una página que no existe corta la construcción del sitio.
  ignoreDeadLinks: false,
  themeConfig: {
    nav: [
      { text: 'Guía', link: '/inicio-rapido' },
      { text: 'Referencia', link: '/api/' },
      { text: 'Changelog', link: `${GITHUB}/blob/main/CHANGELOG.md` },
      { text: 'PyPI', link: 'https://pypi.org/project/tor-session-manager/' },
    ],
    sidebar: [
      {
        text: 'Empezar',
        items: [
          { text: 'Instalación', link: '/instalacion' },
          { text: 'Configurar Tor', link: '/configurar-tor' },
          { text: 'Inicio rápido', link: '/inicio-rapido' },
          { text: 'Cómo funciona', link: '/como-funciona' },
        ],
      },
      {
        text: 'Guías',
        items: [
          { text: 'El cliente', link: '/guias/cliente' },
          { text: 'Circuitos y calidad', link: '/guias/circuitos-y-calidad' },
          { text: 'Elegir el nodo de salida', link: '/guias/nodo-de-salida' },
          { text: 'Pool de circuitos', link: '/guias/pool' },
          { text: 'Bloqueos y auto-rotación', link: '/guias/bloqueos' },
          { text: 'Cliente async', link: '/guias/async' },
          { text: 'Bridges', link: '/guias/bridges' },
          { text: 'Headers, pacing y TLS', link: '/guias/fingerprint' },
          { text: 'Puerto de control directo', link: '/guias/control-directo' },
        ],
      },
      {
        text: 'Herramientas',
        items: [
          { text: 'CLI', link: '/cli' },
          { text: 'Fixture de pytest', link: '/pytest' },
        ],
      },
      {
        text: 'Referencia',
        items: [
          { text: 'Qué garantiza y qué no', link: '/modelo-de-amenazas' },
          { text: 'Política de enrutamiento', link: '/enrutamiento' },
          { text: 'Excepciones', link: '/excepciones' },
          { text: 'Arquitectura', link: '/arquitectura' },
          { text: 'Troubleshooting', link: '/troubleshooting' },
          { text: 'Migrar de 1.x a 2.0', link: '/migracion-2.0' },
          {
            text: 'API',
            link: '/api/',
            collapsed: true,
            items: API_MODULES.map((name) => ({ text: name, link: `/api/${name}` })),
          },
        ],
      },
    ],
    socialLinks: [{ icon: 'github', link: GITHUB }],
    editLink: {
      pattern: `${GITHUB}/edit/main/docs/:path`,
      text: 'Editar esta página en GitHub',
    },
    search: {
      provider: 'local',
      options: {
        translations: {
          button: { buttonText: 'Buscar', buttonAriaLabel: 'Buscar' },
          modal: {
            noResultsText: 'Sin resultados para',
            resetButtonTitle: 'Borrar la búsqueda',
            footer: { selectText: 'elegir', navigateText: 'moverse', closeText: 'cerrar' },
          },
        },
      },
    },
    outline: { label: 'En esta página', level: [2, 3] },
    docFooter: { prev: 'Anterior', next: 'Siguiente' },
    lastUpdated: { text: 'Última actualización' },
    darkModeSwitchLabel: 'Apariencia',
    lightModeSwitchTitle: 'Cambiar a modo claro',
    darkModeSwitchTitle: 'Cambiar a modo oscuro',
    sidebarMenuLabel: 'Menú',
    returnToTopLabel: 'Volver arriba',
    footer: { message: 'Publicado bajo la licencia MIT.' },
  },
});
