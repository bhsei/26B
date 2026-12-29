import { useEffect, useRef, useState, type RefObject } from 'react';
import {
  AccessibilityInfo,
  Animated,
  BackHandler,
  Keyboard,
  Platform,
  ScrollView,
  StyleSheet,
  Text,
  useWindowDimensions,
  View,
  type ScrollViewInstance,
  type ViewInstance,
} from 'react-native';

import { colors } from '../theme';
import { TUTORIAL_STEPS, type TutorialTargets } from '../tutorial';
import { Button, Eyebrow, Heading, styles as ui } from '../ui';

type Box = { x: number; y: number; width: number; height: number };
type Props = {
  step: number;
  onStep: (step: number) => void;
  onEnd: () => void;
  targets: TutorialTargets;
  scroll: RefObject<ScrollViewInstance | null>;
  viewport: RefObject<ViewInstance | null>; // the visible part of the page
  page: RefObject<ViewInstance | null>; // everything inside the scroll view
  footerFixed: boolean;
  layout: number; // changes when the page behind gets another size
};

const PAD = 6; // between a section and its ring
const GAP = 16;

const measure = (view: ViewInstance | null) =>
  new Promise<Box | null>((resolve) => {
    if (!view) return resolve(null);
    view.measureInWindow((x, y, width, height) => resolve({ x, y, width, height }));
  });

/**
 * Tutorial after sign-in (REQ-FUNC-015): rings one section at a time and explains it.
 * It lies over the board, so nothing behind it can be used. It sends and speaks nothing.
 */
export function Tutorial(props: Props) {
  const { step, onStep, onEnd, targets, scroll, viewport, page, footerFixed, layout } = props;
  const { target, title, text } = TUTORIAL_STEPS[step];
  const last = step === TUTORIAL_STEPS.length - 1;
  const overlay = useRef<ViewInstance>(null);
  const card = useRef<ViewInstance>(null);
  const [resized, setResized] = useState(0);
  // The ring, the size of the overlay and the height of the card, measured together.
  const [place, setPlace] = useState<{ box: Box; screen: Box; cardHeight: number } | null>(null);
  const window = useWindowDimensions();
  const screen = place?.screen ?? window;
  const width = Math.min(400, screen.width - 2 * GAP);
  const [glow] = useState(() => new Animated.Value(1));

  useEffect(() => Keyboard.dismiss(), []);

  // The Android back button skips the tutorial, like Escape on the web page.
  useEffect(() => {
    const listener = BackHandler.addEventListener('hardwareBackPress', () => {
      onEnd();
      return true;
    });
    return () => listener.remove();
  }, [onEnd]);

  // Scrolls to the section and finds its place on the screen.
  useEffect(() => {
    let current = true;
    void Promise.all(
      [overlay, card, viewport, page, targets[target]].map((ref) => measure(ref.current)),
    ).then(([over, own, view, content, section]) => {
      if (!current || !over || !own || !view || !content || !section) return;
      let top = section.y;
      if (!(footerFixed && (target === 'generate' || target === 'speak'))) {
        // Calculated, not measured again: a phone reports the new scroll position late.
        const inPage = section.y - content.y;
        const end = Math.max(0, content.height - view.height);
        const y = Math.min(Math.max(0, inPage - PAD - GAP), end);
        scroll.current?.scrollTo({ y, animated: false });
        top = view.y + inPage - y;
      }
      setPlace({
        // Whole numbers, so no light line shows between the dark parts.
        box: {
          x: Math.round(section.x - over.x) - PAD,
          y: Math.round(top - over.y) - PAD,
          width: Math.round(section.width) + 2 * PAD,
          height: Math.round(section.height) + 2 * PAD,
        },
        screen: over,
        cardHeight: own.height,
      });
    });
    return () => {
      current = false;
    };
  }, [target, targets, scroll, viewport, page, footerFixed, layout, resized, width, window.height]);

  // Draws attention to each new section, unless the phone asks for less motion.
  useEffect(() => {
    let current = true;
    const to = (toValue: number) =>
      Animated.timing(glow, { toValue, duration: 450, useNativeDriver: Platform.OS !== 'web' });
    const pulse = Animated.loop(Animated.sequence([to(0.3), to(1)]), { iterations: 3 });
    void AccessibilityInfo.isReduceMotionEnabled().then((reduced) => {
      if (current && !reduced) pulse.start();
    });
    return () => {
      current = false;
      pulse.stop();
      glow.setValue(1);
    };
  }, [step, glow]);

  // Under the section, else over it, else at the bottom of the screen.
  const box = place?.box;
  const cardHeight = place?.cardHeight ?? 0;
  const lowest = screen.height - cardHeight - GAP;
  const below = box ? box.y + box.height + GAP : lowest;
  const above = box ? box.y - GAP - cardHeight : 0;
  const top = Math.max(GAP, below <= lowest ? below : above >= GAP ? above : lowest);
  const left = Math.max(GAP, Math.min(box?.x ?? GAP, screen.width - width - GAP));
  const measureAgain = () => setResized((count) => count + 1);

  return (
    <View
      ref={overlay}
      aria-modal
      onLayout={measureAgain}
      style={StyleSheet.absoluteFill}
    >
      {box ? (
        <>
          <View style={[styles.dark, { top: 0, left: 0, right: 0, height: box.y + EDGE }]} />
          <View
            style={[styles.dark, { top: box.y + box.height - EDGE, left: 0, right: 0, bottom: 0 }]}
          />
          <View
            style={[
              styles.dark,
              { top: box.y + EDGE, left: 0, width: box.x + EDGE, height: box.height - 2 * EDGE },
            ]}
          />
          <View
            style={[
              styles.dark,
              {
                top: box.y + EDGE,
                left: box.x + box.width - EDGE,
                right: 0,
                height: box.height - 2 * EDGE,
              },
            ]}
          />
          <Animated.View
            style={[
              styles.ring,
              { top: box.y, left: box.x, width: box.width, height: box.height, opacity: glow },
            ]}
          />
        </>
      ) : (
        <View style={[styles.dark, StyleSheet.absoluteFill]} />
      )}

      <View
        ref={card}
        onLayout={measureAgain}
        style={[
          styles.card,
          { top, left, width, maxHeight: screen.height - 2 * GAP },
          !box && styles.waiting,
        ]}
      >
        <ScrollView style={ui.sheetBody}>
          <Eyebrow>{`Step ${step + 1} of ${TUTORIAL_STEPS.length}`}</Eyebrow>
          {/* The key makes a screen reader go to the title of every step. */}
          <Heading key={step} focus>
            {title}
          </Heading>
          <Text style={[ui.body, styles.text]}>{text}</Text>
        </ScrollView>
        <Button
          title={last ? 'Start using the app' : 'Next'}
          onPress={last ? onEnd : () => onStep(step + 1)}
        />
        {(step > 0 || !last) && (
          <View style={ui.row}>
            {step > 0 && (
              <Button title="Back" kind="secondary" onPress={() => onStep(step - 1)} grow />
            )}
            {!last && <Button title="Skip tutorial" kind="secondary" onPress={onEnd} grow />}
          </View>
        )}
      </View>
    </View>
  );
}

const EDGE = 3; // the dark parts reach under the ring, so its round corners leave no gap

const styles = StyleSheet.create({
  dark: { position: 'absolute', backgroundColor: colors.shade },
  ring: {
    position: 'absolute',
    pointerEvents: 'none',
    borderWidth: 5,
    borderColor: colors.ring,
    borderRadius: 10,
  },
  card: {
    position: 'absolute',
    gap: 12,
    padding: 18,
    backgroundColor: colors.card,
    borderRadius: 14,
  },
  waiting: { opacity: 0 },
  text: { marginTop: 6 },
});
