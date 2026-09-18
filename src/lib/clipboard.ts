import { Platform, Share } from 'react-native';

export async function copyText(text: string): Promise<'copied' | 'shared'> {
  const clipboard = (
    globalThis as {
      navigator?: { clipboard?: { writeText?: (value: string) => Promise<void> } };
    }
  ).navigator?.clipboard;
  if (clipboard?.writeText) {
    await clipboard.writeText(text);
    return 'copied';
  }
  if (Platform.OS !== 'web') {
    await Share.share({ message: text });
    return 'shared';
  }
  throw new Error('Clipboard unavailable');
}
