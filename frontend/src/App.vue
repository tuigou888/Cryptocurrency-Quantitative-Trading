<template>
  <div class="app-layout">
    <Sidebar />
    <main class="main-content">
      <router-view />
    </main>
    <Toast />
  </div>
</template>

<script setup lang="ts">
import Sidebar from './components/Sidebar.vue';
import Toast from './components/Toast.vue';
</script>
