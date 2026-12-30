import {defineConfig} from 'vite'
import {VitePWA} from 'vite-plugin-pwa'
import tailwind from '@tailwindcss/vite'
export default defineConfig({plugins:[tailwind(),VitePWA({registerType:'autoUpdate',manifest:{name:'Planapp',short_name:'Planapp',theme_color:'#125bfa',display:'standalone'},workbox:{globPatterns:['**/*.{html,js,css,woff2,svg}'],navigateFallbackDenylist:[/^\/api/,/^\/docs/]}})],server:{proxy:{'/api':'http://127.0.0.1:8000'}}})
