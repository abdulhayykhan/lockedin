import { initializeApp } from "https://www.gstatic.com/firebasejs/11.0.2/firebase-app.js";
import { getAuth } from "https://www.gstatic.com/firebasejs/11.0.2/firebase-auth.js";
import { getFirestore } from "https://www.gstatic.com/firebasejs/11.0.2/firebase-firestore.js";

export const firebaseConfig = {
  apiKey: "AIzaSyD00g4BTWq584mE3KhIwLZ0fVUR75GY6R4",
  authDomain: "lockedin-karachi-2026.firebaseapp.com",
  projectId: "lockedin-karachi-2026",
  storageBucket: "lockedin-karachi-2026.firebasestorage.app",
  messagingSenderId: "537643790748",
  appId: "1:537643790748:web:3011d7901b6bfc83e05859"
};

const isLocal = window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1";
const isSeparateStaticDev = ["5500", "5173", "3000"].includes(window.location.port);
export const API_BASE_URL =
  isLocal && isSeparateStaticDev
    ? "http://localhost:8000"
    : window.location.hostname.endsWith(".web.app") || window.location.hostname.endsWith(".firebaseapp.com")
      ? "https://lockedin-khi.vercel.app"
      : "";

export const app = initializeApp(firebaseConfig);
export const auth = getAuth(app);
export const db = getFirestore(app);
