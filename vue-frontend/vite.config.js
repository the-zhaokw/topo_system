import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { resolve } from 'path'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': resolve(__dirname, 'src')
    }
  },
  server: {
    port: 3333,
    host: '0.0.0.0',
    // 端口被占用时自动顺延，避免开发服务器直接退出（表现为“闪退”）
    strictPort: false,
    proxy: {
      '/api': {
        target: 'http://localhost:5000',
        changeOrigin: true,
        timeout: 30000,
        proxyTimeout: 30000,
        configure: (proxy, options) => {
          proxy.on('error', (err, req, res) => {
            console.log('proxy error', err);
          });
          proxy.on('proxyReq', (proxyReq, req, res) => {
            console.log('Sending Request to the Target:', req.method, req.url);
          });
          proxy.on('proxyRes', (proxyRes, req, res) => {
            console.log('Received Response from the Target:', proxyRes.statusCode, req.url);
          });
        }
      },
      '/auth': {
        target: 'http://localhost:5000',
        changeOrigin: true,
        timeout: 30000,
        proxyTimeout: 30000
      },
      '/uploads': {
        target: 'http://localhost:5000',
        changeOrigin: true,
        timeout: 60000,
        proxyTimeout: 60000
      }
    }
  },
  // 预览生产构建产物时同样需要代理到 Flask 后端
  preview: {
    port: 3333,
    host: '0.0.0.0',
    strictPort: false,
    // 允许通过内网穿透域名访问
    allowedHosts: true,
    proxy: {
      '/api': {
        target: 'http://localhost:5000',
        changeOrigin: true,
        timeout: 30000,
        proxyTimeout: 30000
      },
      '/auth': {
        target: 'http://localhost:5000',
        changeOrigin: true,
        timeout: 30000,
        proxyTimeout: 30000
      },
      '/uploads': {
        target: 'http://localhost:5000',
        changeOrigin: true,
        timeout: 60000,
        proxyTimeout: 60000
      }
    }
  },
  build: {
    outDir: 'dist',
    assetsDir: 'assets',
    // 代码分割优化
    rollupOptions: {
      output: {
        // 将大型依赖分包
        // 注意：必须用函数形式，并把 vue 及其内部包（@vue/*）放进同一个
        // 分包。若写成 { 'vue-vendor': ['vue', ...] } 这种对象形式，rollup
        // 会把 element-plus 与 vue 共享的 @vue/* 模块划到 element-plus
        // 分包，两个分包互相 import 形成循环依赖，生产构建运行时抛出
        // "Cannot access 'xx' before initialization"（TDZ 错误）。
        manualChunks(id) {
          if (!id.includes('node_modules')) return
          const p = id.replace(/\\/g, '/')
          if (p.includes('/node_modules/element-plus/') || p.includes('/node_modules/@element-plus/')) {
            return 'element-plus'
          }
          if (/\/node_modules\/(@vue|vue|vue-router|pinia|vue-demi)\//.test(p)) {
            return 'vue-vendor'
          }
          if (/\/node_modules\/(axios|dayjs)\//.test(p)) {
            return 'utils'
          }
        },
        // 静态资源命名
        chunkFileNames: 'js/[name]-[hash].js',
        entryFileNames: 'js/[name]-[hash].js',
        assetFileNames: (assetInfo) => {
          const info = assetInfo.name.split('.')
          const ext = info[info.length - 1]
          if (/\.(png|jpe?g|gif|svg|webp|ico)$/i.test(assetInfo.name)) {
            return 'img/[name]-[hash][extname]'
          }
          if (/\.(woff2?|eot|ttf|otf)$/i.test(assetInfo.name)) {
            return 'fonts/[name]-[hash][extname]'
          }
          return 'assets/[name]-[hash][extname]'
        }
      }
    },
    // 压缩配置
    minify: 'esbuild',
    // 源码映射（生产环境关闭）
    sourcemap: false,
    // 报告压缩后大小
    reportCompressedSize: true
  }
})
