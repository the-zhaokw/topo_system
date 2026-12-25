import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { resolve } from 'path'
import http from 'node:http'
import { existsSync, readFileSync } from 'node:fs'

// Node 19+ 的 http.globalAgent 默认开启 keep-alive，而 Flask 开发服务器（Werkzeug）
// 响应用的是 Connection: close。代理复用这种已被上游关闭的连接时会解析出错
// （Parse Error: Data after `Connection: close`），Vite 4 的代理错误处理再往已
// end 的响应里写数据，在 Node 22+ 会抛 ERR_STREAM_WRITE_AFTER_END 直接把 dev server 打挂。
// 这里显式关闭 keep-alive，每个请求新建连接。
const noKeepAliveAgent = new http.Agent({ keepAlive: false })

// 代理出错时安全收尾，避免二次写响应导致进程崩溃
function handleProxyError(err, req, res) {
  console.error('[dev-proxy] error at', req?.url, '-', err?.message || err)
  try {
    if (res && typeof res.writeHead === 'function' && !res.headersSent && !res.writableEnded) {
      res.writeHead(502, { 'Content-Type': 'text/plain; charset=utf-8' })
      res.end('后端服务不可用（http://localhost:5000 未响应）')
    } else if (res && typeof res.end === 'function' && !res.writableEnded) {
      res.end()
    }
  } catch (e) {
    // 忽略：响应可能已被 Vite 内部错误处理关闭
  }
}

// 本地 HTTPS 开发证书（SAN 覆盖 localhost / 127.0.0.1 / 172.18.36.249）
// 重新生成：openssl req -x509 -newkey rsa:2048 -nodes -days 3650 \
//   -keyout ../certs/dev-key.pem -out ../certs/dev-cert.pem \
//   -subj "/CN=TOPO Local Dev" \
//   -addext "subjectAltName=DNS:localhost,IP:127.0.0.1,IP:172.18.36.249"
const certKeyPath = resolve(__dirname, '../certs/dev-key.pem')
const certPath = resolve(__dirname, '../certs/dev-cert.pem')
const httpsOptions = existsSync(certKeyPath) && existsSync(certPath)
  ? { key: readFileSync(certKeyPath), cert: readFileSync(certPath) }
  : false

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
    // 自签名证书：让 blob URL / 媒体预览处于安全上下文，消除 insecure connection 警告
    https: httpsOptions,
    // 端口被占用时自动顺延，避免开发服务器直接退出（表现为“闪退”）
    strictPort: false,
    proxy: {
      '/api': {
        target: 'http://localhost:5000',
        changeOrigin: true,
        agent: noKeepAliveAgent,
        timeout: 30000,
        proxyTimeout: 30000,
        configure: (proxy) => {
          proxy.on('error', handleProxyError);
        }
      },
      '/auth': {
        target: 'http://localhost:5000',
        changeOrigin: true,
        agent: noKeepAliveAgent,
        timeout: 30000,
        proxyTimeout: 30000,
        configure: (proxy) => {
          proxy.on('error', handleProxyError);
        }
      },
      '/uploads': {
        target: 'http://localhost:5000',
        changeOrigin: true,
        agent: noKeepAliveAgent,
        timeout: 60000,
        proxyTimeout: 60000,
        configure: (proxy) => {
          proxy.on('error', handleProxyError);
        }
      },
      // HTTPS 页面上 WebSocket 必须走 wss，同源代理可避免 mixed content
      '/socket.io': {
        target: 'http://localhost:5000',
        changeOrigin: true,
        ws: true,
        agent: noKeepAliveAgent,
        timeout: 60000,
        proxyTimeout: 60000,
        configure: (proxy) => {
          proxy.on('error', handleProxyError);
        }
      }
    }
  },
  // 预览生产构建产物时同样需要代理到 Flask 后端
  preview: {
    port: 3333,
    host: '0.0.0.0',
    strictPort: false,
    https: httpsOptions,
    // 允许通过内网穿透域名访问
    allowedHosts: true,
    proxy: {
      '/api': {
        target: 'http://localhost:5000',
        changeOrigin: true,
        agent: noKeepAliveAgent,
        timeout: 30000,
        proxyTimeout: 30000,
        configure: (proxy) => {
          proxy.on('error', handleProxyError);
        }
      },
      '/auth': {
        target: 'http://localhost:5000',
        changeOrigin: true,
        agent: noKeepAliveAgent,
        timeout: 30000,
        proxyTimeout: 30000,
        configure: (proxy) => {
          proxy.on('error', handleProxyError);
        }
      },
      '/uploads': {
        target: 'http://localhost:5000',
        changeOrigin: true,
        agent: noKeepAliveAgent,
        timeout: 60000,
        proxyTimeout: 60000,
        configure: (proxy) => {
          proxy.on('error', handleProxyError);
        }
      },
      '/socket.io': {
        target: 'http://localhost:5000',
        changeOrigin: true,
        ws: true,
        agent: noKeepAliveAgent,
        timeout: 60000,
        proxyTimeout: 60000,
        configure: (proxy) => {
          proxy.on('error', handleProxyError);
        }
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
          if (p.includes('/node_modules/echarts/') || p.includes('/node_modules/zrender/')) {
            return 'echarts'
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
    // element-plus 作为独立 vendor chunk 约 1MB，属于按需路由加载的第三方库，
    // 不是无效代码；提高阈值避免每次构建出现无意义的告警。
    chunkSizeWarningLimit: 1200,
    // 压缩配置
    minify: 'esbuild',
    // 源码映射（生产环境关闭）
    sourcemap: false,
    // 报告压缩后大小
    reportCompressedSize: true
  }
})
