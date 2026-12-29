import Feather from '@expo/vector-icons/Feather';
import { useEffect, useRef, type ComponentProps, type ReactNode, type Ref } from 'react';
import {
  AccessibilityInfo,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
  type TextInputProps,
  type TextInstance,
  type ViewInstance,
} from 'react-native';

import { colors, MAX_WIDTH, TOUCH } from './theme';

export type IconName = ComponentProps<typeof Feather>['name'];

type ButtonProps = {
  title: string;
  onPress: () => void;
  kind?: 'primary' | 'secondary' | 'warning';
  icon?: IconName;
  disabled?: boolean;
  grow?: boolean;
  ref?: Ref<ViewInstance>;
};

export function Button(props: ButtonProps) {
  const { title, onPress, kind = 'primary', icon, disabled, grow, ref } = props;
  const ink = { primary: '#ffffff', secondary: colors.primary, warning: colors.warning }[kind];
  return (
    <Pressable
      ref={ref}
      role="button"
      aria-label={title}
      aria-disabled={!!disabled}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        kind !== 'primary' && { backgroundColor: colors.card, borderColor: ink },
        kind === 'primary' && pressed && { backgroundColor: colors.primaryDark },
        kind !== 'primary' && pressed && { backgroundColor: colors.selected },
        grow && styles.grow,
        disabled && styles.disabled,
      ]}
    >
      {icon && <Feather name={icon} size={18} color={ink} />}
      <Text style={[styles.buttonText, { color: ink }]}>{title}</Text>
    </Pressable>
  );
}

type FieldProps = Omit<TextInputProps, 'ref'> & { label: string; ref?: Ref<ViewInstance> };

export function Field({ label, ref, ...input }: FieldProps) {
  return (
    <View ref={ref} style={styles.field}>
      <Text style={styles.label}>{label}</Text>
      <TextInput
        aria-label={label}
        placeholderTextColor="#68756f"
        style={[styles.input, input.editable === false && styles.disabled]}
        {...input}
      />
    </View>
  );
}

export function Card({ children }: { children: ReactNode }) {
  return <View style={styles.card}>{children}</View>;
}

export function Eyebrow({ children }: { children: string }) {
  return <Text style={styles.eyebrow}>{children}</Text>;
}

type HeadingProps = { children: string; large?: boolean; focus?: boolean };

/** With `focus`, a screen reader starts here when the heading appears. */
export function Heading({ children, large, focus }: HeadingProps) {
  const text = useRef<TextInstance>(null);
  useEffect(() => {
    if (focus && text.current && Platform.OS !== 'web') {
      AccessibilityInfo.sendAccessibilityEvent(text.current, 'focus');
    }
  }, [focus]);
  return (
    <Text ref={text} role="heading" style={large ? styles.title : styles.heading}>
      {children}
    </Text>
  );
}

type StatusProps = { children: string; quiet?: boolean };

/**
 * Text that changes while the user works. Screen readers announce it, except when it is
 * `quiet`: they must not talk over the sentence the user is speaking.
 */
export function Status({ children, quiet }: StatusProps) {
  // aria-live covers Android; iOS needs an explicit announcement.
  useEffect(() => {
    if (children && !quiet && Platform.OS === 'ios') {
      AccessibilityInfo.announceForAccessibility(children);
    }
  }, [children, quiet]);
  // The live region must be a View that stays there; Android ignores it on a Text.
  return (
    <View aria-live={quiet ? 'off' : 'polite'} style={!children && styles.empty}>
      {!!children && <Text style={styles.status}>{children}</Text>}
    </View>
  );
}

type SheetProps = { visible: boolean; title: string; onClose: () => void; children: ReactNode };

export function Sheet({ visible, title, onClose, children }: SheetProps) {
  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
      <View style={styles.overlay}>
        <View style={styles.sheet} aria-modal>
          <Heading>{title}</Heading>
          <ScrollView style={styles.sheetBody}>{children}</ScrollView>
          <Button title="Close" onPress={onClose} />
        </View>
      </View>
    </Modal>
  );
}

export const styles = StyleSheet.create({
  page: { width: '100%', maxWidth: MAX_WIDTH, alignSelf: 'center' },
  button: {
    minHeight: TOUCH,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
    paddingVertical: 12,
    paddingHorizontal: 18,
    backgroundColor: colors.primary,
    borderWidth: 1,
    borderColor: colors.primary,
    borderRadius: 9,
  },
  buttonText: { fontSize: 16, fontWeight: '600', textAlign: 'center', flexShrink: 1 },
  grow: { flexGrow: 1, flexBasis: 120, paddingHorizontal: 8 },
  disabled: { opacity: 0.45 },
  field: { gap: 8 },
  label: { fontSize: 16, fontWeight: '600', color: colors.text },
  input: {
    minHeight: TOUCH,
    fontSize: 16,
    color: colors.text,
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: 8,
    paddingHorizontal: 12,
    paddingVertical: 12,
  },
  card: {
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.cardBorder,
    borderRadius: 14,
    padding: 18,
    gap: 16,
  },
  eyebrow: { fontSize: 12.5, fontWeight: '700', letterSpacing: 1.6, color: colors.eyebrow },
  title: { fontSize: 40, fontWeight: '700', letterSpacing: -1.6, color: colors.text },
  heading: { fontSize: 23, fontWeight: '700', lineHeight: 30, color: colors.text },
  intro: { fontSize: 17, lineHeight: 24, color: colors.muted },
  help: { fontSize: 14, lineHeight: 20, color: colors.muted },
  body: { fontSize: 16, lineHeight: 24, color: colors.text },
  status: { fontSize: 15, lineHeight: 22, color: colors.text },
  empty: { position: 'absolute' }, // takes no gap in the layout
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  overlay: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    padding: 20,
    backgroundColor: colors.overlay,
  },
  sheet: {
    width: '100%',
    maxWidth: 600,
    maxHeight: '85%',
    gap: 14,
    padding: 22,
    backgroundColor: colors.card,
    borderRadius: 14,
  },
  sheetBody: { flexGrow: 0, flexShrink: 1 },
});
