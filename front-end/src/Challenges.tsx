import { useEffect, useRef, useState } from "react";
import { apiRequest } from "./api";
const WASM_URL = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@1.5.0/wasm";
const ANALYSIS_TIMEOUT_MS = 45000;
const MODELS = {
  gesture: "https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/latest/gesture_recognizer.task",
  object: "https://storage.googleapis.com/mediapipe-models/object_detector/efficientdet_lite0/float16/latest/efficientdet_lite0.tflite",
};
type VisionModule = typeof import("@mediapipe/tasks-vision");
type VisionFileset = Awaited<ReturnType<VisionModule["FilesetResolver"]["forVisionTasks"]>>;
let visionFilesetPromise: Promise<{ vision: VisionModule; fileset: VisionFileset }> | null = null;

function prefersLowBandwidth() {
  const connection = (navigator as Navigator & {
    connection?: { effectiveType?: string; saveData?: boolean };
  }).connection;
  return Boolean(connection?.saveData) || ["slow-2g", "2g", "3g"].includes(connection?.effectiveType || "");
}

function getVisionFileset() {
  if (!visionFilesetPromise) {
    visionFilesetPromise = import("@mediapipe/tasks-vision")
      .then(async vision => ({
        vision,
        fileset: await vision.FilesetResolver.forVisionTasks(WASM_URL),
      }))
      .catch(error => {
        visionFilesetPromise = null;
        throw error;
      });
  }
  return visionFilesetPromise;
}

export type ChallengeId = "meme" | "sticker" | "gesture" | "object";
export type ChallengeResult = {
  challengeResult: "success" | "fail" | "unanalyzed";
  challengeDetail: string;
};
type Props = {
  challengeId: ChallengeId;
  instruction: string;
  duration: number;
  target: string;
  groupCode: string;
  pseudo: string;
  onComplete: (result: ChallengeResult) => void;
  onSkip: () => void;
};
type Phase = "idle" | "countdown" | "capturing" | "analyzing" | "uploading" | "upload-error" | "done";

function classifyColor(bitmap: ImageBitmap): string | null {
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d", { willReadFrequently: true });
  if (!context) return null;
  canvas.width = 32;
  canvas.height = 32;
  context.drawImage(bitmap, 0, 0, 32, 32);
  const pixels = context.getImageData(0, 0, 32, 32).data;
  const counts = { red: 0, blue: 0, green: 0, yellow: 0 };
  for (let index = 0; index < pixels.length; index += 4) {
    const red = pixels[index] / 255;
    const green = pixels[index + 1] / 255;
    const blue = pixels[index + 2] / 255;
    const max = Math.max(red, green, blue);
    const min = Math.min(red, green, blue);
    const delta = max - min;
    if (max < 0.18 || delta < 0.2) continue;
    let hue: number;
    if (max === red) hue = 60 * (((green - blue) / delta) % 6);
    else if (max === green) hue = 60 * ((blue - red) / delta + 2);
    else hue = 60 * ((red - green) / delta + 4);
    if (hue < 0) hue += 360;

    if (hue < 20 || hue >= 340) counts.red += 1;
    else if (hue >= 40 && hue <= 68) counts.yellow += 1;
    else if (hue >= 80 && hue <= 165) counts.green += 1;
    else if (hue >= 190 && hue <= 265) counts.blue += 1;
  }
  const [color, count] = Object.entries(counts).sort((a, b) => b[1] - a[1])[0];
  return count ? color : null;
}

async function analyzeImage(image: ImageBitmap, challengeId: ChallengeId, target: string): Promise<ChallengeResult> {
  const { vision, fileset } = await getVisionFileset();
  if (challengeId === "gesture") {
    const recognizer = await vision.GestureRecognizer.createFromOptions(fileset, {
      baseOptions: { modelAssetPath: MODELS.gesture },
      runningMode: "IMAGE",
      numHands: 2,
    });
    try {
      const result = recognizer.recognize(image);
      const categories = result.gestures.flat();
      const found = categories
        .filter(category => category.categoryName !== "None")
        .sort((a, b) => b.score - a.score)[0];
      const matches = found?.categoryName.replace(/[^a-z]/gi, "").toLowerCase() === target.replace(/[^a-z]/gi, "").toLowerCase();
      return {
        challengeResult: matches ? "success" : "fail",
        challengeDetail: found
          ? `Geste reconnu : ${found.categoryName}. Geste demandé : ${target}.`
          : `Aucun geste reconnu. Geste demandé : ${target}.`,
      };
    } finally {
      recognizer.close();
    }
  }

  const detector = await vision.ObjectDetector.createFromOptions(fileset, {
    baseOptions: { modelAssetPath: MODELS.object },
    runningMode: "IMAGE",
    scoreThreshold: 0.35,
    maxResults: 5,
  });
  try {
    const detections = detector.detect(image).detections;
    const detectedObject = detections
      .flatMap(detection => detection.categories)
      .sort((a, b) => b.score - a.score)[0];
    if (!detectedObject) {
      return { challengeResult: "fail", challengeDetail: "Aucun objet détecté dans l’image." };
    }
    const color = classifyColor(image);
    const expectedColor: Record<string, string> = {
      rouge: "red",
      bleu: "blue",
      vert: "green",
      jaune: "yellow",
    };
    const success = color === expectedColor[target.toLowerCase()];
    return {
      challengeResult: success ? "success" : "fail",
      challengeDetail: `Objet détecté : ${detectedObject.categoryName}. Couleur dominante : ${color || "indéterminée"} (cible : ${target}).`,
    };
  } finally {
    detector.close();
  }
}

async function analyzeWithFallback(image: ImageBitmap | null, challengeId: ChallengeId, target: string): Promise<ChallengeResult> {
  if (challengeId === "meme" || challengeId === "sticker") {
    return {
      challengeResult: "unanalyzed",
      challengeDetail: "Défi imitation du mème WhatsApp, image sauvegardée sans analyse.",
    };
  }
  if (prefersLowBandwidth()) {
    return {
      challengeResult: "unanalyzed",
      challengeDetail: "Analyse désactivée pour économiser les données de ta connexion.",
    };
  }
  let timeoutId = 0;
  try {
    if (!image) throw new Error("Image indisponible pour l’analyse.");
    return await Promise.race([
      analyzeImage(image, challengeId, target),
      new Promise<never>((_, reject) => {
        timeoutId = window.setTimeout(() => reject(new Error("Analyse plus longue que 45 secondes.")), ANALYSIS_TIMEOUT_MS);
      }),
    ]);
  } catch (error) {
    console.warn("MediaPipe n’a pas pu analyser cette image.", error);
    return {
      challengeResult: "unanalyzed",
      challengeDetail: `Analyse indisponible, image sauvegardée sans résultat IA. ${error instanceof Error ? error.message : ""}`.trim(),
    };
  } finally {
    window.clearTimeout(timeoutId);
  }
}

export function ChallengeCapture({
  challengeId,
  instruction,
  duration,
  target,
  groupCode,
  pseudo,
  onComplete,
  onSkip,
}: Props) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const previewUrlRef = useRef<string | null>(null);
  const blobRef = useRef<Blob | null>(null);
  const uploadResultRef = useRef<ChallengeResult | null>(null);
  const uploadIdRef = useRef<string | null>(null);
  const captureRef = useRef<() => void>(() => undefined);
  const [phase, setPhase] = useState<Phase>("idle");
  const [timeLeft, setTimeLeft] = useState(duration);
  const [previewUrl, setPreviewUrl] = useState("");
  const [error, setError] = useState("");

  function stopCamera() {
    streamRef.current?.getTracks().forEach(track => track.stop());
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
  }

  useEffect(() => () => {
    stopCamera();
    if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current);
  }, []);

  useEffect(() => {
    if (phase !== "countdown") return;
    const timer = window.setInterval(() => {
      setTimeLeft(value => Math.max(0, value - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [phase]);

  async function start() {
    setError("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: {
          facingMode: "user",
          width: { ideal: 768 },
          height: { ideal: 768 },
        },
      });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      setTimeLeft(duration);
      setPhase("countdown");
    } catch {
      stopCamera();
      setError("La caméra n’est pas accessible. Autorise son utilisation ou passe ce défi.");
      setPhase("idle");
    }
  }

  async function capture() {
    setPhase("capturing");
    try {
      const video = videoRef.current;
      if (!video || !video.videoWidth || !video.videoHeight) {
        throw new Error("La caméra n’a pas encore fourni d’image.");
      }
      const lowBandwidth = prefersLowBandwidth();
      const maxDimension = lowBandwidth ? 480 : 640;
      const maxBytes = lowBandwidth ? 180 * 1024 : 350 * 1024;
      const scale = Math.min(1, maxDimension / Math.max(video.videoWidth, video.videoHeight));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(video.videoWidth * scale);
      canvas.height = Math.round(video.videoHeight * scale);
      const context = canvas.getContext("2d");
      if (!context) throw new Error("Impossible de préparer l’image.");
      context.translate(canvas.width, 0);
      context.scale(-1, 1);
      context.drawImage(video, 0, 0, canvas.width, canvas.height);

      const encode = (source: HTMLCanvasElement, quality: number) => new Promise<Blob>((resolve, reject) => {
        source.toBlob(blob => blob ? resolve(blob) : reject(new Error("La capture d’image a échoué.")), "image/webp", quality);
      });
      let blob = await encode(canvas, lowBandwidth ? 0.62 : 0.72);
      if (blob.size > maxBytes) blob = await encode(canvas, lowBandwidth ? 0.46 : 0.56);
      if (blob.size > maxBytes) {
        const reducedCanvas = document.createElement("canvas");
        const reducedScale = Math.min(1, 320 / Math.max(canvas.width, canvas.height));
        reducedCanvas.width = Math.round(canvas.width * reducedScale);
        reducedCanvas.height = Math.round(canvas.height * reducedScale);
        const reducedContext = reducedCanvas.getContext("2d");
        if (!reducedContext) throw new Error("Impossible de réduire la taille de l’image.");
        reducedContext.drawImage(canvas, 0, 0, reducedCanvas.width, reducedCanvas.height);
        blob = await encode(reducedCanvas, 0.42);
      }
      if (blob.size > 500 * 1024) throw new Error("L’image reste trop lourde après compression.");

      if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current);
      previewUrlRef.current = URL.createObjectURL(blob);
      setPreviewUrl(previewUrlRef.current);
      blobRef.current = blob;
      stopCamera();
      setPhase(challengeId === "meme" || lowBandwidth ? "uploading" : "analyzing");
      let result: ChallengeResult;
      if (challengeId === "meme" || challengeId === "sticker" || lowBandwidth) {
        result = await analyzeWithFallback(null, challengeId, target);
      } else {
        const image = await createImageBitmap(blob);
        try {
          result = await analyzeWithFallback(image, challengeId, target);
        } finally {
          image.close();
        }
      }
      uploadResultRef.current = result;
      await upload(blob, result);
    } catch (caught) {
      stopCamera();
      setError(caught instanceof Error ? caught.message : "La capture a échoué.");
      setPhase("idle");
    }
  }

  async function upload(blob: Blob, result: ChallengeResult) {
    setPhase("uploading");
    setError("");
    const form = new FormData();
    form.append("file", blob, `${challengeId}.webp`);
    form.append("groupCode", groupCode);
    form.append("pseudo", pseudo);
    form.append("challengeId", challengeId);
    form.append("challengeResult", result.challengeResult);
    form.append("challengeDetail", result.challengeDetail);
    if (!uploadIdRef.current) uploadIdRef.current = crypto.randomUUID();
    form.append("uploadId", uploadIdRef.current);
    try {
      await apiRequest<{ imageId: string; url: string }>("/api/upload", {
        method: "POST",
        body: form,
      }, 60000, true);
      setPhase("done");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "L’envoi de la photo a échoué.");
      setPhase("upload-error");
    }
  }

  useEffect(() => {
    captureRef.current = () => {
      void capture();
    };
  });

  useEffect(() => {
    if (phase === "countdown" && timeLeft === 0) captureRef.current();
  }, [phase, timeLeft]);

  return (
    <section className="challenge-page">
      <video
        ref={videoRef}
        className={phase === "countdown" ? "challenge-camera" : "challenge-camera hidden"}
        playsInline
        muted
        aria-label="Aperçu caméra"
      />
      {phase === "idle" && (
        <div className="challenge-card">
          <p className="question-kicker">Défi photo · {duration} secondes</p>
          {challengeId === "meme" && (
            <div className="whatsapp-meme" aria-label="Mème WhatsApp à imiter">
              <div className="whatsapp-meme-header">
                <span aria-hidden="true">‹</span>
                <div><strong>Le groupe des amis</strong><small>WhatsApp · 5 membres</small></div>
                <span aria-hidden="true">⋮</span>
              </div>
              <div className="whatsapp-meme-chat">
                <p className="whatsapp-bubble">J’arrive dans 5 minutes 😭<small>21:04 ✓✓</small></p>
                <p className="whatsapp-bubble whatsapp-bubble-reply">Nous à 22h, toujours en train d’attendre… 👀<small>21:58</small></p>
                <strong className="whatsapp-caption">IMITE LA RÉACTION DE CE MÈME</strong>
              </div>
            </div>
          )}
          <h2>{instruction}</h2>
          {error && <p className="form-error" role="alert">{error}</p>}
          <div className="challenge-actions">
            <button className="primary-btn" type="button" onClick={() => void start()}>Commencer le défi</button>
            <button className="text-btn" type="button" onClick={onSkip}>Passer ce défi</button>
          </div>
        </div>
      )}
      {phase === "countdown" && (
        <div className="countdown-overlay">
          <p>{timeLeft > 2 ? "Prépare-toi" : "Maintiens la pose"}</p>
          <strong>{timeLeft}</strong>
        </div>
      )}
      {phase === "capturing" && <div className="challenge-status">Capture de l’instant…</div>}
      {phase === "analyzing" && (
        <div className="challenge-status">
          {challengeId === "gesture"
            ? "Préparation du modèle MediaPipe… le premier chargement peut prendre quelques secondes."
            : "Analyse de l’image…"}
        </div>
      )}
      {phase === "uploading" && <div className="challenge-status">Envoi sécurisé de la photo…</div>}
      {phase === "upload-error" && (
        <div className="challenge-card challenge-error">
          {previewUrl && <img src={previewUrl} alt="Photo prête à être envoyée" />}
          <p className="form-error" role="alert">{error}</p>
          <div className="challenge-actions">
            <button className="primary-btn" type="button" onClick={() => {
              if (blobRef.current && uploadResultRef.current) void upload(blobRef.current, uploadResultRef.current);
            }}>Réessayer l’envoi</button>
            <button className="text-btn" type="button" onClick={onSkip}>Passer ce défi</button>
          </div>
        </div>
      )}
      {phase === "done" && (
        <div className="challenge-card challenge-done">
          {previewUrl && <img src={previewUrl} alt="Photo du défi" />}
          <p className="question-kicker">Instant sauvegardé</p>
          <h2>{uploadResultRef.current?.challengeResult === "success" ? "Défi réussi !" : uploadResultRef.current?.challengeResult === "unanalyzed" ? "Défi non analysé" : "Défi terminé"}</h2>
          <p>{uploadResultRef.current?.challengeDetail}</p>
          <button className="primary-btn" type="button" onClick={() => uploadResultRef.current && onComplete(uploadResultRef.current)}>Continuer</button>
        </div>
      )}
    </section>
  );
}
