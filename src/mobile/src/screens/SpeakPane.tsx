import Feather from '@expo/vector-icons/Feather';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import type { Suggestion } from '../api';
import { colors, TOUCH } from '../theme';
import { TUTORIAL_SENTENCES, type TutorialTargets } from '../tutorial';
import { Card, Eyebrow, Heading, styles as ui } from '../ui';

type Props = {
  suggestions: Suggestion[];
  chosen: string | null;
  onChoose: (id: string) => void;
  onBack: () => void;
  busy: boolean;
  tutorial: boolean;
  targets: TutorialTargets;
};

export function SpeakPane(props: Props) {
  const { suggestions, chosen, onChoose, onBack, busy, tutorial, targets } = props;
  return (
    <Card>
      <Pressable role="button" aria-label="Back to context" disabled={busy} onPress={onBack} style={styles.back}>
        <Text style={styles.backText}>← Back to context</Text>
      </Pressable>
      <View>
        <Eyebrow>02 / CHOOSE AND SPEAK</Eyebrow>
        <Heading focus={!tutorial}>Your voice. Your choice.</Heading>
      </View>
      <View ref={targets.sentences} role="radiogroup" style={styles.list}>
        {suggestions.map(({ id, text }) => {
          const selected = id === chosen;
          return (
            <Pressable
              key={id}
              role="radio"
              aria-checked={selected}
              aria-disabled={busy}
              disabled={busy}
              onPress={() => onChoose(id)}
              style={[styles.choice, selected && styles.choiceOn]}
            >
              <Feather
                name={selected ? 'check-circle' : 'circle'}
                size={24}
                color={selected ? colors.primary : colors.muted}
              />
              <Text style={styles.sentence}>{text}</Text>
            </Pressable>
          );
        })}
        {!suggestions.length && tutorial && (
          <>
            <Text style={ui.help}>Example</Text>
            {TUTORIAL_SENTENCES.map((text) => (
              <View key={text} style={styles.choice}>
                <Feather name="circle" size={24} color={colors.muted} />
                <Text style={styles.sentence}>{text}</Text>
              </View>
            ))}
          </>
        )}
        {!suggestions.length && !tutorial && (
          <Text style={ui.body}>No new options. Go back and change your input.</Text>
        )}
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  back: { minHeight: TOUCH, justifyContent: 'center', alignSelf: 'flex-start' },
  backText: { fontSize: 16, fontWeight: '700', color: colors.primary },
  list: { gap: 12 },
  choice: {
    minHeight: 64,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    padding: 16,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 10,
    backgroundColor: colors.card,
  },
  choiceOn: { borderColor: colors.primary, backgroundColor: colors.selected },
  sentence: { flex: 1, fontSize: 19, lineHeight: 27, color: colors.text },
});
