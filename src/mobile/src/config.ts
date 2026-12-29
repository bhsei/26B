import Constants from 'expo-constants';
import { Platform } from 'react-native';

const API_PORT = 8000;

// In development the API runs on the same computer as the Expo server, so its address
// is known. EXPO_PUBLIC_API_URL replaces it, for example for a hosted backend.
function findApiUrl(): string {
  const configured = process.env.EXPO_PUBLIC_API_URL?.trim();
  if (configured) return configured.replace(/\/+$/, '');
  const host =
    Platform.OS === 'web'
      ? globalThis.location?.hostname
      : Constants.expoConfig?.hostUri?.split(':')[0];
  return host ? `http://${host}:${API_PORT}` : '';
}

export const API_URL = findApiUrl();
