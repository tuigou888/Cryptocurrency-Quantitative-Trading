import { createApp } from 'vue';
import App from './App.vue';
import router from './router';
import './styles/global.css';

const app = createApp(App);
app.use(router);

// Global error handler
app.config.errorHandler = (err, instance, info) => {
  console.error('[Global] Unhandled error:', err, 'in', info)
}

app.mount('#app');
