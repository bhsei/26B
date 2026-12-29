import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AccessibilityInfo,
  BackHandler,
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  StyleSheet,
  Text,
  useWindowDimensions,
  View,
  type ScrollViewInstance,
  type ViewInstance,
} from 'react-native';

import {
  generate,
  providerName,
  sendFeedback,
  signOut,
  symbolIdeas,
  type Generation,
  type SymbolIdea,
  type User,
} from '../api';
import { feedback, type RequestError, type SaveSnapshot } from '../feedback';
import { discardPhoto, pickPhoto, type Photo } from '../photo';
import { prepareSpeech, speak, stopSpeaking } from '../speech';
import { colors, KEYBOARD } from '../theme';
import { tilesForPlace } from '../tiles';
import {
  createTargets,
  rememberTutorial,
  TUTORIAL_PLACE,
  TUTORIAL_STEPS,
  tutorialSeen,
} from '../tutorial';
import { Button, Eyebrow, Heading, Status, styles as ui } from '../ui';
import { ContextPane } from './ContextPane';
import { SpeakPane } from './SpeakPane';
import { Tutorial } from './Tutorial';

const NO_IDEAS =
  'No ideas for this place yet. Try café, restaurant or post office, or type what you want to say.';

type Props = { user: User; onLeave: (reason: string) => void };

export function Board({ user, onLeave }: Props) {
  const [pane, setPane] = useState<'context' | 'speak'>('context');
  const [place, setPlace] = useState('');
  const [intent, setIntent] = useState('');
  const [symbols, setSymbols] = useState<string[]>([]);
  const [photo, setPhoto] = useState<Photo | null>(null);
  const [ideas, setIdeas] = useState<SymbolIdea[]>([]);
  const [ideasMessage, setIdeasMessage] = useState('');
  const [result, setResult] = useState<Generation | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  const [provider, setProvider] = useState(''); // empty until the server has told it
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('Ready when you are.');
  const [speaking, setSpeaking] = useState(false);
  const [saves, setSaves] = useState<SaveSnapshot>({ hasSaved: false, jobs: [] });

  // The step of the tutorial, or null. It opens by itself the first time.
  const [tutorial, setTutorial] = useState(() => (tutorialSeen(user.id) ? null : 0));
  const [layout, setLayout] = useState(0);
  const [targets] = useState(createTargets);
  const viewport = useRef<ViewInstance>(null);
  const page = useRef<ViewInstance>(null);
  const tutorialButton = useRef<ViewInstance>(null);
  const inTutorial = tutorial !== null;
  const moved = () => setLayout((count) => count + 1);

  const { height, fontScale } = useWindowDimensions();
  const locked = useRef(false);
  const scroll = useRef<ScrollViewInstance>(null);
  const [saver] = useState(() =>
    feedback.createSaver({ send: sendFeedback, onChange: setSaves, timeoutMs: 5000 }),
  );

  useEffect(() => {
    void prepareSpeech();
    // Without an answer there is no badge; the next suggestions bring the name too.
    providerName().then(setProvider, () => {});
    return () => {
      stopSpeaking();
      saver.clear();
    };
  }, [saver]);

  useEffect(() => scroll.current?.scrollTo({ y: 0, animated: false }), [pane]);

  // After the tutorial the user starts at the top, at the button that opens it again.
  useEffect(() => {
    if (!inTutorial) return;
    return () => {
      scroll.current?.scrollTo({ y: 0, animated: false });
      if (tutorialButton.current && Platform.OS !== 'web') {
        AccessibilityInfo.sendAccessibilityEvent(tutorialButton.current, 'focus');
      }
    };
  }, [inTutorial]);

  const endTutorial = useCallback(() => {
    rememberTutorial(user.id);
    setTutorial(null);
  }, [user.id]);

  // Removes the copy of a photo that was replaced, removed or left behind.
  useEffect(() => (photo ? () => discardPhoto(photo.uri) : undefined), [photo]);

  // The Android back button returns to the context instead of closing the app.
  useEffect(() => {
    if (pane !== 'speak') return;
    const listener = BackHandler.addEventListener('hardwareBackPress', () => {
      if (!busy) setPane('context');
      return true;
    });
    return () => listener.remove();
  }, [pane, busy]);

  /** Shows the error, or goes back to the sign-in page when the session is over. */
  function report(error: unknown, show: (message: string) => void = setStatus) {
    const failure: RequestError = feedback.normalizeError(error);
    if (failure.code === 'CANCELLED') return;
    if (failure.status === 401) onLeave('Your session has ended. Sign in again.');
    else if (failure.code === 'CSRF_FAILED') onLeave('Your session changed. Sign in again.');
    else show(failure.message);
  }

  /** Runs one request at a time. The ref also stops a second tap before React redraws. */
  async function exclusive(work: () => Promise<void>, show?: (message: string) => void) {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    try {
      await work();
    } catch (error) {
      report(error, show);
    } finally {
      locked.current = false;
      setBusy(false);
    }
  }

  /** Old suggestions never stay on the screen after an input changes. */
  function inputsChanged() {
    setResult(null);
    setChosen(null);
    silence();
    setStatus('Inputs changed. Generate new suggestions.');
  }

  function changePlace(text: string) {
    setPlace(text);
    // Only symbols on the board may be sent.
    const visible = new Set(tilesForPlace(text).map((tile) => tile.symbol));
    setSymbols((current) => current.filter((symbol) => visible.has(symbol)));
    setIdeas([]);
    setIdeasMessage('');
    inputsChanged();
  }

  function toggleSymbol(symbol: string) {
    setSymbols((current) =>
      current.includes(symbol) ? current.filter((item) => item !== symbol) : [...current, symbol],
    );
    inputsChanged();
  }

  // Exclusive, so a request can never leave without a photo that is still loading.
  const choosePhoto = (source: 'camera' | 'gallery') =>
    exclusive(async () => {
      const picked = await pickPhoto(source);
      if (!picked) return;
      setPhoto(picked);
      inputsChanged();
    });

  function suggestSymbols() {
    const available = tilesForPlace(place).map((tile) => tile.symbol);
    setIdeas([]);
    if (!place.trim()) return setIdeasMessage('First type where you are, for example café.');
    if (!available.length) return setIdeasMessage(NO_IDEAS);
    void exclusive(async () => {
      setIdeasMessage('Looking for ideas…');
      const found = await symbolIdeas(available);
      setIdeas(found);
      setIdeasMessage(found.length ? 'Pick one, or choose None of these. Nothing is spoken.' : NO_IDEAS);
    }, setIdeasMessage);
  }

  function closeIdeas() {
    setIdeas([]);
    setIdeasMessage('');
  }

  function pickIdea(symbol: string, label: string) {
    closeIdeas();
    setSymbols([symbol]);
    inputsChanged();
    setStatus(`${label} selected. Press Suggest sentences.`);
  }

  async function requestSentences(parent?: string) {
    const data = await generate(
      {
        scene_hint: place.trim(),
        intent_text: intent.trim(),
        // In board order, like the web page: the server compares ordered lists.
        selected_symbols: tilesForPlace(place)
          .map((tile) => tile.symbol)
          .filter((symbol) => symbols.includes(symbol)),
        ...(parent && { parent_request_id: parent }),
      },
      photo,
    );
    setResult(data);
    setChosen(null);
    setProvider(data.provider);
    setPane('speak');
    setStatus(data.notice || 'Choose a sentence. Nothing is spoken automatically.');
  }

  const run = (message: string, work: () => Promise<void>) =>
    exclusive(async () => {
      setStatus(message);
      await work();
    });

  function suggestSentences() {
    if (!intent.trim() && !symbols.length) {
      setStatus('Select a symbol or enter your intention.');
      return;
    }
    void run('Preparing suggestions…', () => requestSentences());
  }

  function reject() {
    if (!result) return;
    const parent = result.request_id;
    silence();
    void run('Looking for different options…', async () => {
      await saver.save(parent, 'rejected');
      await requestSentences(parent);
    });
  }

  function confirmAndSpeak() {
    const sentence = result?.suggestions.find((item) => item.id === chosen);
    if (!result || !sentence) return;
    speak(sentence.text, (message, active) => {
      setStatus(message);
      setSpeaking(active);
    });
    // The save line shows a failure. Nothing here may leave the page, not even an ended
    // session: that would cut off the sentence.
    saver.save(result.request_id, 'accepted', sentence.id).catch(() => {});
  }

  function silence() {
    stopSpeaking();
    setSpeaking(false);
  }

  function stop() {
    silence();
    setStatus('Speech stopped.');
  }

  const leave = () =>
    run('Signing out…', async () => {
      await signOut();
      onLeave('');
    });

  const failed = saves.jobs.filter((job) => job.state === 'failed');
  const saving = saves.jobs.length > failed.length;
  const saveMessage = failed.length
    ? `${failed.length === 1 ? 'Selection not saved.' : `${failed.length} selections not saved.`} ${failed[failed.length - 1].message}`
    : saving
      ? 'Saving your selection…'
      : saves.hasSaved
        ? 'Saved.'
        : '';

  const badge = provider !== '' && (
    <View style={styles.badge}>
      <Text style={styles.badgeText}>
        {provider === 'mock' ? (
          <>
            <Text style={styles.strong}>Demo mode</Text> · Fixed water and coffee phrases. Photos
            are checked, but not analyzed.
          </>
        ) : (
          <>
            <Text style={styles.strong}>AI suggestions</Text> · Sentences are written by an AI
            model and can be wrong. Nothing is spoken until you choose.
          </>
        )}
      </Text>
    </View>
  );

  // The tutorial only changes what is shown: the inputs and sentences of the user stay.
  const shownPane = tutorial === null ? pane : TUTORIAL_STEPS[tutorial].pane;
  const shownPlace = inTutorial && !tilesForPlace(place).length ? TUTORIAL_PLACE : place;

  // On a low screen or with very large text a fixed footer would hide the sentences.
  const footerInPage = height < 500 || fontScale > 1.3;
  const footer = (
    <View style={footerInPage ? styles.footerPage : styles.footer}>
      <View style={[ui.page, styles.footerContent]}>
        <Status quiet={speaking || inTutorial}>{[status, saveMessage].filter(Boolean).join(' · ')}</Status>
        {failed.length > 0 && (
          <Button
            title={failed.length > 1 ? `Retry saving (${failed.length})` : 'Retry save'}
            kind="warning"
            onPress={() => void saver.retryFailed()}
            disabled={saving}
          />
        )}
        {shownPane === 'context' ? (
          <Button
            ref={targets.generate}
            title="Suggest sentences"
            onPress={suggestSentences}
            disabled={busy}
          />
        ) : (
          <View ref={targets.speak} style={styles.footerContent}>
            <Button
              title="Confirm and speak"
              icon="volume-2"
              onPress={confirmAndSpeak}
              disabled={busy || !chosen}
            />
            <View style={ui.row}>
              <Button
                title="Reject and try again"
                kind="secondary"
                onPress={reject}
                disabled={busy || !result?.suggestions.length}
                grow
              />
              <Button title="Stop speaking" kind="secondary" onPress={stop} grow />
            </View>
          </View>
        )}
      </View>
    </View>
  );

  return (
    <View style={styles.fill}>
      <KeyboardAvoidingView behavior={KEYBOARD} aria-hidden={inTutorial} style={styles.fill}>
        <View ref={viewport} onLayout={moved} style={styles.fill}>
          <ScrollView
            ref={scroll}
            onContentSizeChange={moved}
            keyboardShouldPersistTaps="handled"
            automaticallyAdjustKeyboardInsets
          >
            <View ref={page} style={[ui.page, styles.content]}>
              <View style={styles.account}>
                <Text style={[ui.help, styles.email]} numberOfLines={1}>
                  {user.email}
                </Text>
                <Button title="Sign out" kind="secondary" onPress={leave} disabled={busy} />
              </View>

              {shownPane === 'context' ? (
                <>
                  <View>
                    <Eyebrow>B — THE OUTLIERS</Eyebrow>
                    <Heading large>Find the words.</Heading>
                    <Text style={ui.intro}>A small communication prototype for everyday requests.</Text>
                    <View style={styles.tutorialButton}>
                      <Button
                        ref={tutorialButton}
                        title="Show tutorial"
                        kind="secondary"
                        onPress={() => setTutorial(0)}
                        disabled={busy}
                      />
                    </View>
                  </View>
                  {badge}
                  <ContextPane
                    place={shownPlace}
                    onPlace={changePlace}
                    intent={intent}
                    onIntent={(text) => {
                      setIntent(text);
                      inputsChanged();
                    }}
                    symbols={symbols}
                    onToggle={toggleSymbol}
                    ideas={ideas}
                    ideasMessage={ideasMessage}
                    onSuggest={suggestSymbols}
                    onPickIdea={pickIdea}
                    onCloseIdeas={closeIdeas}
                    photo={photo}
                    onPhoto={choosePhoto}
                    onRemovePhoto={() => {
                      setPhoto(null);
                      inputsChanged();
                    }}
                    busy={busy}
                    targets={targets}
                  />
                </>
              ) : (
                <>
                  {badge}
                  <SpeakPane
                    suggestions={result?.suggestions ?? []}
                    chosen={chosen}
                    onChoose={setChosen}
                    onBack={() => setPane('context')}
                    busy={busy}
                    tutorial={inTutorial}
                    targets={targets}
                  />
                </>
              )}

              {footerInPage && footer}
            </View>
          </ScrollView>
        </View>

        {!footerInPage && footer}
      </KeyboardAvoidingView>
      {tutorial !== null && (
        <Tutorial
          step={tutorial}
          onStep={setTutorial}
          onEnd={endTutorial}
          targets={targets}
          scroll={scroll}
          viewport={viewport}
          page={page}
          footerFixed={!footerInPage}
          layout={layout}
        />
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  content: { padding: 16, gap: 18 },
  account: { flexDirection: 'row', alignItems: 'center', justifyContent: 'flex-end', gap: 12 },
  email: { flexShrink: 1 },
  badge: {
    padding: 12,
    backgroundColor: colors.selected,
    borderWidth: 1,
    borderColor: '#c8e6c9',
    borderRadius: 8,
  },
  badgeText: { fontSize: 14, lineHeight: 20, color: colors.primary },
  strong: { fontWeight: '700' },
  footer: {
    backgroundColor: colors.card,
    borderTopWidth: 1,
    borderTopColor: colors.cardBorder,
    paddingHorizontal: 16,
    paddingVertical: 12,
  },
  footerPage: { paddingVertical: 4 },
  footerContent: { gap: 10 },
  tutorialButton: { alignSelf: 'flex-start', marginTop: 14 },
});
