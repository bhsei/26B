import Feather from '@expo/vector-icons/Feather';
import { useRef, useState } from 'react';
import { Image, Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { imageUrl, lexicon, type LexiconItem, type SymbolIdea } from '../api';
import { feedback } from '../feedback';
import type { Photo } from '../photo';
import { colors, TOUCH } from '../theme';
import { tilesForPlace } from '../tiles';
import type { TutorialTargets } from '../tutorial';
import { Button, Card, Eyebrow, Field, Heading, Sheet, Status, styles as ui } from '../ui';

type Props = {
  place: string;
  onPlace: (text: string) => void;
  intent: string;
  onIntent: (text: string) => void;
  symbols: string[];
  onToggle: (symbol: string) => void;
  ideas: SymbolIdea[];
  ideasMessage: string;
  onSuggest: () => void;
  onPickIdea: (symbol: string, label: string) => void;
  onCloseIdeas: () => void;
  photo: Photo | null;
  onPhoto: (source: 'camera' | 'gallery') => void;
  onRemovePhoto: () => void;
  busy: boolean;
  targets: TutorialTargets;
};

export function ContextPane(props: Props) {
  const { place, symbols, ideas, photo, busy, targets } = props;
  const [helpOpen, setHelpOpen] = useState(false);
  const [tableOpen, setTableOpen] = useState(false);
  const [table, setTable] = useState({ items: [] as LexiconItem[], message: '' });
  const tableRequest = useRef(0);
  const tiles = tilesForPlace(place);
  // Tiles grow with the text size of the phone, so long words still fit.
  const scale = Math.min(Math.max(useWindowDimensions().fontScale, 1), 2);
  const tileSize = { flexBasis: 92 * scale, maxWidth: 150 * scale };

  async function openTable() {
    const id = ++tableRequest.current;
    const show = (items: LexiconItem[], message: string) => {
      if (id === tableRequest.current) setTable({ items, message });
    };
    setTableOpen(true);
    show([], 'Loading symbol table…');
    try {
      const items = await lexicon(place);
      show(items, items.length ? '' : 'No symbols found for this context.');
    } catch (error) {
      show([], feedback.normalizeError(error).message);
    }
  }

  return (
    <Card>
      <View>
        <Eyebrow>01 / CONTEXT</Eyebrow>
        <Heading>What would you like to say?</Heading>
      </View>

      <View ref={targets.place} style={styles.place}>
        <Field
          label="Where are you?"
          value={place}
          onChangeText={props.onPlace}
          placeholder="Describe the scene"
          maxLength={500}
          editable={!busy}
        />
        <View style={ui.row}>
          <Button title="Symbol Table" icon="book-open" onPress={openTable} disabled={busy} grow />
          <Button
            ref={targets.ideas}
            title="Suggest for me"
            kind="secondary"
            onPress={props.onSuggest}
            disabled={busy}
            grow
          />
        </View>
      </View>
      <Status>{props.ideasMessage}</Status>

      {ideas.length > 0 && (
        <View style={styles.ideas}>
          <Text style={ui.label}>Ideas for this place</Text>
          <View style={styles.grid}>
            {ideas.map(({ symbol, accepted_before }) => {
              const tile = tiles.find((item) => item.symbol === symbol);
              if (!tile) return null;
              const badge = accepted_before ? 'Chosen before' : 'New';
              return (
                <Pressable
                  key={symbol}
                  role="button"
                  aria-label={`${tile.label}, ${badge}`}
                  disabled={busy}
                  onPress={() => props.onPickIdea(symbol, tile.label)}
                  style={({ pressed }) => [styles.tile, tileSize, styles.idea, pressed && styles.tileOn]}
                >
                  <Image source={{ uri: imageUrl(tile.image) }} style={styles.symbol} />
                  <Text style={styles.tileText}>{tile.label}</Text>
                  <Text style={styles.badge}>{badge}</Text>
                </Pressable>
              );
            })}
          </View>
          <Button title="None of these" kind="secondary" onPress={props.onCloseIdeas} />
        </View>
      )}

      <Text style={ui.label}>Select symbols</Text>
      <View ref={targets.symbols} style={styles.grid}>
        {tiles.map((tile) => {
          const selected = symbols.includes(tile.symbol);
          return (
            <Pressable
              key={tile.symbol}
              role="checkbox"
              aria-checked={selected}
              aria-disabled={busy}
              aria-label={tile.label}
              disabled={busy}
              onPress={() => props.onToggle(tile.symbol)}
              style={[styles.tile, tileSize, selected && styles.tileOn]}
            >
              {selected && (
                <Feather name="check-circle" size={20} color={colors.primary} style={styles.check} />
              )}
              <Image source={{ uri: imageUrl(tile.image) }} style={styles.symbol} />
              <Text style={styles.tileText}>{tile.label}</Text>
            </Pressable>
          );
        })}
        {!tiles.length && (
          <Pressable
            role="button"
            aria-label="Help"
            onPress={() => setHelpOpen(true)}
            style={({ pressed }) => [styles.tile, tileSize, pressed && styles.tileOn]}
          >
            <Feather name="alert-circle" size={48} color={colors.text} />
            <Text style={styles.tileText}>Help</Text>
          </Pressable>
        )}
      </View>

      <Field
        ref={targets.intent}
        label="Or describe your intention"
        value={props.intent}
        onChangeText={props.onIntent}
        placeholder="For example: I want water"
        maxLength={500}
        editable={!busy}
      />

      <Text style={ui.label}>
        Scene photo <Text style={ui.help}>(optional)</Text>
      </Text>
      {photo ? (
        <View ref={targets.photo} style={styles.preview}>
          <Image source={{ uri: photo.uri }} style={styles.photo} aria-label="Selected scene" />
          <Pressable
            role="button"
            aria-label="Remove photo"
            disabled={busy}
            onPress={props.onRemovePhoto}
            style={styles.remove}
          >
            <Text style={styles.removeText}>✕ Remove photo</Text>
          </Pressable>
        </View>
      ) : (
        <View ref={targets.photo} style={ui.row}>
          {(['camera', 'gallery'] as const).map((source) => (
            <Pressable
              key={source}
              role="button"
              disabled={busy}
              onPress={() => props.onPhoto(source)}
              style={({ pressed }) => [styles.photoButton, pressed && styles.tileOn]}
            >
              <Feather name={source === 'camera' ? 'camera' : 'image'} size={28} color={colors.text} />
              <Text style={styles.photoText}>{source === 'camera' ? 'Take Photo' : 'Gallery'}</Text>
            </Pressable>
          ))}
        </View>
      )}
      <Text style={ui.help}>Photos are made smaller before sending and are not saved.</Text>

      <Sheet visible={helpOpen} title="Need Help?" onClose={() => setHelpOpen(false)}>
        <Text style={ui.body}>
          Type where you are, for example café, restaurant, street, post office or shopping. Tap the
          symbols you need and press “Suggest sentences”. Then choose a sentence to speak.
        </Text>
      </Sheet>

      <Sheet visible={tableOpen} title="Symbol Table" onClose={() => setTableOpen(false)}>
        <Text style={ui.help}>Find the meaning of each symbol</Text>
        <Status>{table.message}</Status>
        {table.items.map((item) => (
          <View key={item.image} style={styles.lexiconItem}>
            <Image source={{ uri: imageUrl(item.image) }} style={styles.lexiconImage} />
            <View style={styles.lexiconText}>
              <Text style={ui.label}>{item.name}</Text>
              <Text style={ui.help}>{item.description}</Text>
            </View>
          </View>
        ))}
      </Sheet>
    </Card>
  );
}

const styles = StyleSheet.create({
  place: { gap: 16 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  tile: {
    flexGrow: 1,
    minHeight: 128,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
    paddingVertical: 12,
    paddingHorizontal: 6,
    backgroundColor: colors.card,
    borderWidth: 2,
    borderColor: colors.border,
    borderRadius: 12,
  },
  idea: { maxWidth: '100%', minWidth: 120 },
  tileOn: { borderColor: colors.primary, backgroundColor: colors.selected },
  check: { position: 'absolute', top: 6, right: 6 },
  symbol: { width: 64, height: 64, resizeMode: 'contain' },
  tileText: { fontSize: 15, fontWeight: '700', textAlign: 'center', color: colors.text },
  ideas: { gap: 12, padding: 14, borderWidth: 1, borderColor: colors.border, borderRadius: 12 },
  badge: {
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderRadius: 6,
    overflow: 'hidden',
    fontSize: 13,
    color: colors.primary,
    backgroundColor: colors.selected,
  },
  photoButton: {
    flexGrow: 1,
    flexBasis: 120,
    minHeight: 84,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    borderWidth: 2,
    borderStyle: 'dashed',
    borderColor: colors.border,
    borderRadius: 10,
    backgroundColor: colors.photo,
  },
  photoText: { fontSize: 15, fontWeight: '600', color: colors.text },
  preview: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    padding: 8,
    borderWidth: 1,
    borderColor: colors.cardBorder,
    borderRadius: 8,
  },
  photo: { width: 84, height: 84, borderRadius: 6 },
  remove: { minHeight: TOUCH, justifyContent: 'center', paddingHorizontal: 8 },
  removeText: { fontSize: 15, fontWeight: '600', color: colors.danger },
  lexiconItem: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
    marginTop: 10,
    padding: 10,
    backgroundColor: colors.photo,
    borderWidth: 1,
    borderColor: colors.cardBorder,
    borderRadius: 8,
  },
  lexiconImage: { width: 48, height: 48, resizeMode: 'contain' },
  lexiconText: { flex: 1, gap: 2 },
});
