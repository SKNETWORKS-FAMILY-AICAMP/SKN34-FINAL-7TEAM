import { FilesetResolver, ObjectDetector } from '@mediapipe/tasks-vision';
import simdLoader from '../../../node_modules/@mediapipe/tasks-vision/wasm/vision_wasm_internal.js?url&no-inline';
import simdBinary from '../../../node_modules/@mediapipe/tasks-vision/wasm/vision_wasm_internal.wasm?url&no-inline';
import scalarLoader from '../../../node_modules/@mediapipe/tasks-vision/wasm/vision_wasm_nosimd_internal.js?url&no-inline';
import scalarBinary from '../../../node_modules/@mediapipe/tasks-vision/wasm/vision_wasm_nosimd_internal.wasm?url&no-inline';
import modelAssetPath from './models/efficientdet_lite0_int8.tflite?url';

export async function createPersonDetector() {
  const simd = await FilesetResolver.isSimdSupported();
  const detector = await ObjectDetector.createFromOptions({
    wasmLoaderPath: simd ? simdLoader : scalarLoader,
    wasmBinaryPath: simd ? simdBinary : scalarBinary,
  }, {
    baseOptions: { modelAssetPath, delegate: 'CPU' },
    runningMode: 'VIDEO',
    categoryAllowlist: ['person'],
    scoreThreshold: 0.4,
  });

  return {
    hasPerson(video, timestamp) {
      const { detections } = detector.detectForVideo(video, timestamp);
      // Ignore distant passersby so they do not keep the kiosk session open.
      return detections.some(({ boundingBox }) =>
        boundingBox && boundingBox.height >= video.videoHeight * 0.25);
    },
    close: () => detector.close(),
  };
}
