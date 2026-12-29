import { useState } from 'react';
import { KeyboardAvoidingView, ScrollView, StyleSheet, Text } from 'react-native';

import { signIn, type User } from '../api';
import { feedback } from '../feedback';
import { KEYBOARD } from '../theme';
import { Button, Card, Eyebrow, Field, Heading, Status, styles as ui } from '../ui';

type Props = { message: string; onSignedIn: (user: User) => void; onRetry?: () => void };

export function SignIn({ message, onSignedIn, onRetry }: Props) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [status, setStatus] = useState(message);
  const [busy, setBusy] = useState(false);

  async function submit() {
    if (busy) return;
    if (!email.trim() || !password) {
      setStatus('Enter your email address and your password.');
      return;
    }
    setBusy(true);
    setStatus('Signing in…');
    try {
      onSignedIn(await signIn(email.trim(), password));
    } catch (error) {
      setPassword('');
      setStatus(feedback.normalizeError(error).message);
      setBusy(false);
    }
  }

  return (
    <KeyboardAvoidingView behavior={KEYBOARD} style={styles.fill}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets>
        <Card>
          <Eyebrow>B — THE OUTLIERS</Eyebrow>
          <Heading large>Welcome back</Heading>
          <Text style={ui.intro}>Sign in to access your communication space.</Text>
          <Field
            label="Email address"
            value={email}
            onChangeText={setEmail}
            placeholder="name@example.com"
            autoCapitalize="none"
            autoCorrect={false}
            autoComplete="email"
            keyboardType="email-address"
            editable={!busy}
          />
          <Field
            label="Password"
            value={password}
            onChangeText={setPassword}
            placeholder="••••••••"
            secureTextEntry
            autoCapitalize="none"
            autoComplete="current-password"
            onSubmitEditing={submit}
            editable={!busy}
          />
          <Status>{status}</Status>
          {onRetry && <Button title="Try again" kind="secondary" onPress={onRetry} disabled={busy} />}
          <Button title="Sign In" onPress={submit} disabled={busy} />
          <Text style={[ui.help, styles.center]}>
            For an account or password reset, contact the project team.
          </Text>
        </Card>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  content: {
    flexGrow: 1,
    justifyContent: 'center',
    width: '100%',
    maxWidth: 440,
    alignSelf: 'center',
    padding: 16,
  },
  center: { textAlign: 'center' },
});
