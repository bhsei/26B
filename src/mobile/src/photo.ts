import { File, Paths } from 'expo-file-system';
import { ImageManipulator, SaveFormat } from 'expo-image-manipulator';
import * as ImagePicker from 'expo-image-picker';
import { Platform } from 'react-native';

export type Photo = { uri: string };

const MAX_SIDE = 1600;

/** Deletes a copy made by the app. The original in the gallery is never touched. */
export function discardPhoto(uri: string): void {
  if (Platform.OS === 'web' || !uri.startsWith(Paths.cache.uri)) return;
  try {
    new File(uri).delete();
  } catch {
    // Already gone. The system also clears this folder when it needs space.
  }
}

// Phone photos can be HEIC or larger than the server limits (5 MiB, 20 MP). A smaller
// JPEG copy always fits, and it has no location data.
async function shrink(asset: ImagePicker.ImagePickerAsset): Promise<Photo> {
  const image = ImageManipulator.manipulate(asset.uri);
  if (Math.max(asset.width, asset.height) > MAX_SIDE) {
    image.resize(asset.width >= asset.height ? { width: MAX_SIDE } : { height: MAX_SIDE });
  }
  const result = await (await image.renderAsync()).saveAsync({
    compress: 0.8,
    format: SaveFormat.JPEG,
  });
  return { uri: result.uri };
}

/** Returns null when the user closes the camera or the gallery without a photo. */
export async function pickPhoto(source: 'camera' | 'gallery'): Promise<Photo | null> {
  if (source === 'camera' && Platform.OS !== 'web') {
    const permission = await ImagePicker.requestCameraPermissionsAsync();
    if (!permission.granted) {
      throw new Error('Camera access is off. Allow it in the phone settings, or use Gallery.');
    }
  }
  const options: ImagePicker.ImagePickerOptions = { mediaTypes: ['images'] };
  const result =
    source === 'camera'
      ? await ImagePicker.launchCameraAsync(options)
      : await ImagePicker.launchImageLibraryAsync(options);
  if (result.canceled) return null;
  try {
    return await shrink(result.assets[0]);
  } catch {
    throw new Error('This photo could not be read. Choose another one.');
  } finally {
    discardPhoto(result.assets[0].uri);
  }
}

export async function appendPhoto(form: FormData, photo: Photo): Promise<void> {
  if (Platform.OS === 'web') {
    form.append('image', await (await fetch(photo.uri)).blob(), 'scene.jpg');
  } else {
    // Expo's fetch reads the bytes of a File; the { uri } form of React Native is refused.
    form.append('image', new File(photo.uri) as unknown as Blob);
  }
}
