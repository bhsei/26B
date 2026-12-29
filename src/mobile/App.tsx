import { StatusBar } from 'expo-status-bar';
import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, StyleSheet } from 'react-native';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';

import { currentUser, type User } from './src/api';
import { feedback } from './src/feedback';
import { Board } from './src/screens/Board';
import { SignIn } from './src/screens/SignIn';
import { colors } from './src/theme';

export default function App() {
  const [checking, setChecking] = useState(true);
  const [user, setUser] = useState<User | null>(null);
  const [message, setMessage] = useState('');
  const [offline, setOffline] = useState(false); // the session could not be checked

  // The cookie of the last sign-in may still be valid.
  const resume = useCallback(async () => {
    setChecking(true);
    setOffline(false);
    setMessage('');
    try {
      setUser(await currentUser());
    } catch (error) {
      const failure = feedback.normalizeError(error);
      if (failure.status !== 401) {
        setMessage(failure.message);
        setOffline(true);
      }
    } finally {
      setChecking(false);
    }
  }, []);

  useEffect(() => void resume(), [resume]);

  const leave = useCallback((reason: string) => {
    setMessage(reason);
    setOffline(false);
    setUser(null);
  }, []);

  return (
    <SafeAreaProvider>
      <StatusBar style="dark" />
      <SafeAreaView style={styles.screen}>
        {checking ? (
          <ActivityIndicator
            aria-label="Loading"
            color={colors.primary}
            size="large"
            style={styles.loading}
          />
        ) : user ? (
          <Board user={user} onLeave={leave} />
        ) : (
          <SignIn message={message} onSignedIn={setUser} onRetry={offline ? resume : undefined} />
        )}
      </SafeAreaView>
    </SafeAreaProvider>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.page },
  loading: { flex: 1 },
});
