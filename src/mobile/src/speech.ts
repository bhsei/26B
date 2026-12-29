import { setAudioModeAsync } from 'expo-audio';
import * as Speech from 'expo-speech';
import { Platform } from 'react-native';

const NO_VOICE = 'No English voice was found on this device. Show the sentence on the screen instead.';

// Android accepts only a language code here. With "en-US" it silently uses the language
// of the phone, so an English sentence would get, for example, a Chinese voice.
const LANGUAGE = Platform.OS === 'android' ? 'en' : 'en-US';

let englishVoice: boolean | null = null; // null: not known, so speech is tried anyway
let current = 0; // late events of an earlier sentence are ignored

export async function prepareSpeech(): Promise<void> {
  // An iPhone with the silent switch on must still speak a confirmed sentence.
  if (Platform.OS === 'ios') await setAudioModeAsync({ playsInSilentMode: true }).catch(() => {});
  try {
    const voices = await Speech.getAvailableVoicesAsync();
    englishVoice = voices.length
      ? voices.some((voice) => voice.language.toLowerCase().startsWith('en'))
      : null;
  } catch {
    englishVoice = null;
  }
}

/** Speaks a sentence the user confirmed. Status texts are shown and never spoken. */
export function speak(text: string, onStatus: (message: string, speaking: boolean) => void): void {
  stopSpeaking();
  if (englishVoice === false) {
    onStatus(NO_VOICE, false);
    return;
  }
  const id = current;
  const finish = (message: string) => () => {
    if (id === current) onStatus(message, false);
  };
  onStatus('Speaking…', true);
  Speech.speak(text, {
    language: LANGUAGE,
    onDone: finish('Finished speaking.'),
    onError: finish('Speech could not play. Check the English voice of this device.'),
  });
}

export function stopSpeaking(): void {
  current += 1;
  void Speech.stop();
}
