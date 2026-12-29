import { File, Paths } from 'expo-file-system';
import { createRef, type RefObject } from 'react';
import { Platform, type ViewInstance } from 'react-native';

import steps from './tutorial.json';

export type TutorialTarget =
  | 'place'
  | 'ideas'
  | 'symbols'
  | 'intent'
  | 'photo'
  | 'generate'
  | 'sentences'
  | 'speak';
export type TutorialStep = {
  target: TutorialTarget;
  pane: 'context' | 'speak';
  title: string;
  text: string;
};
export type TutorialTargets = Record<TutorialTarget, RefObject<ViewInstance | null>>;

export const TUTORIAL_STEPS = steps as TutorialStep[];
// Shown only where the user has nothing yet, like showExamples() on the web page.
export const TUTORIAL_PLACE = 'café';
export const TUTORIAL_SENTENCES = [
  'I would like a coffee, please.',
  'Could I have a coffee, please?',
];

export const createTargets = (): TutorialTargets => ({
  place: createRef(),
  ideas: createRef(),
  symbols: createRef(),
  intent: createRef(),
  photo: createRef(),
  generate: createRef(),
  sentences: createRef(),
  speak: createRef(),
});

// One empty mark per account, so the tutorial opens by itself only once on this phone.
const mark = (userId: string) => new File(Paths.document, `tutorial-${userId}`);
const webKey = (userId: string) => `outliers.tutorial.${userId}`;

export function tutorialSeen(userId: string): boolean {
  try {
    if (Platform.OS === 'web') return localStorage.getItem(webKey(userId)) !== null;
    return mark(userId).exists;
  } catch {
    return false;
  }
}

export function rememberTutorial(userId: string): void {
  try {
    if (Platform.OS === 'web') localStorage.setItem(webKey(userId), 'seen');
    else mark(userId).create({ overwrite: true });
  } catch {
    // Without the mark the tutorial only opens again at the next start.
  }
}
