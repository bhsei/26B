import { Platform } from 'react-native';

// Colours and shapes of the web page (app/static/style.css).
export const colors = {
  page: '#f3f5f0',
  card: '#ffffff',
  text: '#172a2a',
  muted: '#53635d',
  eyebrow: '#426860',
  primary: '#245e4f',
  primaryDark: '#1b483d',
  border: '#68756f', // darker than the web: controls need contrast (REQ-INT-007)
  cardBorder: '#dce4db',
  selected: '#e8f5e9',
  photo: '#f8f9fa',
  danger: '#b3261e',
  warning: '#b45309',
  overlay: 'rgba(0, 0, 0, 0.5)',
  shade: 'rgba(10, 25, 22, 0.62)', // around the section the tutorial explains
  ring: '#f59e0b',
};

// iOS scrolls to the focused field by itself (automaticallyAdjustKeyboardInsets);
// Android needs the padding of KeyboardAvoidingView.
export const KEYBOARD = Platform.OS === 'android' ? 'padding' : undefined;

export const MAX_WIDTH = 720; // keeps lines short on a tablet
export const TOUCH = 48; // REQ-INT-007 asks for at least 44
