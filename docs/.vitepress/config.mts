import { defineConfig, type DefaultTheme } from 'vitepress';

const GITHUB = 'https://github.com/PabloAlaniz/tor-session-manager';

// La referencia de la API se genera desde los docstrings (`npm run docs:api`), una página por
// módulo. La lista es la misma que usa `tools/gen_api.py`. Es una sola para los dos idiomas.
const API_MODULES = [
  'tor_session_manager',
  'tor_session_manager.control',
  'tor_session_manager.exceptions',
];

const apiItems: DefaultTheme.SidebarItem = {
  text: 'API',
  link: '/api/',
  collapsed: true,
  items: API_MODULES.map((name) => ({ text: name, link: `/api/${name}` })),
};

const es: DefaultTheme.Config = {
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
        apiItems,
      ],
    },
  ],
  editLink: {
    pattern: `${GITHUB}/edit/main/docs/:path`,
    text: 'Editar esta página en GitHub',
  },
  outline: { label: 'En esta página', level: [2, 3] },
  docFooter: { prev: 'Anterior', next: 'Siguiente' },
  lastUpdated: { text: 'Última actualización' },
  langMenuLabel: 'Cambiar de idioma',
  darkModeSwitchLabel: 'Apariencia',
  lightModeSwitchTitle: 'Cambiar a modo claro',
  darkModeSwitchTitle: 'Cambiar a modo oscuro',
  sidebarMenuLabel: 'Menú',
  returnToTopLabel: 'Volver arriba',
  footer: { message: 'Publicado bajo la licencia MIT.' },
};

const en: DefaultTheme.Config = {
  nav: [
    { text: 'Guide', link: '/en/quickstart' },
    { text: 'Reference', link: '/api/' },
    { text: 'Changelog', link: `${GITHUB}/blob/main/CHANGELOG.md` },
    { text: 'PyPI', link: 'https://pypi.org/project/tor-session-manager/' },
  ],
  sidebar: [
    {
      text: 'Getting started',
      items: [
        { text: 'Installation', link: '/en/installation' },
        { text: 'Configuring Tor', link: '/en/configuring-tor' },
        { text: 'Quickstart', link: '/en/quickstart' },
        { text: 'How it works', link: '/en/how-it-works' },
      ],
    },
    {
      text: 'Guides',
      items: [
        { text: 'The client', link: '/en/guides/client' },
        { text: 'Circuits and quality', link: '/en/guides/circuits-and-quality' },
        { text: 'Choosing the exit node', link: '/en/guides/exit-node' },
        { text: 'Circuit pool', link: '/en/guides/pool' },
        { text: 'Blocks and auto-rotation', link: '/en/guides/blocking' },
        { text: 'Async client', link: '/en/guides/async' },
        { text: 'Bridges', link: '/en/guides/bridges' },
        { text: 'Headers, pacing and TLS', link: '/en/guides/fingerprint' },
        { text: 'Direct control port', link: '/en/guides/direct-control' },
      ],
    },
    {
      text: 'Tools',
      items: [
        { text: 'CLI', link: '/en/cli' },
        { text: 'pytest fixture', link: '/en/pytest' },
      ],
    },
    {
      text: 'Reference',
      items: [
        { text: 'What it guarantees and what it does not', link: '/en/threat-model' },
        { text: 'Routing policy', link: '/en/routing' },
        { text: 'Exceptions', link: '/en/exceptions' },
        { text: 'Architecture', link: '/en/architecture' },
        { text: 'Troubleshooting', link: '/en/troubleshooting' },
        { text: 'Migrating from 1.x to 2.0', link: '/en/migration-2.0' },
        apiItems,
      ],
    },
  ],
  editLink: {
    pattern: `${GITHUB}/edit/main/docs/:path`,
    text: 'Edit this page on GitHub',
  },
  outline: { level: [2, 3] },
  footer: { message: 'Released under the MIT License.' },
};

export default defineConfig({
  title: 'Tor Session Manager',
  base: '/tor-session-manager/',
  cleanUrls: true,
  lastUpdated: true,
  // Un enlace a una página que no existe corta la construcción del sitio.
  ignoreDeadLinks: false,
  locales: {
    root: {
      label: 'Español',
      lang: 'es',
      description:
        'Librería Python para gestionar sesiones Tor y rotar circuitos programáticamente',
      themeConfig: es,
    },
    en: {
      label: 'English',
      lang: 'en',
      description: 'Python library to manage Tor sessions and rotate circuits programmatically',
      themeConfig: en,
    },
  },
  themeConfig: {
    socialLinks: [{ icon: 'github', link: GITHUB }],
    search: {
      provider: 'local',
      options: {
        locales: {
          root: {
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
      },
    },
  },
});
