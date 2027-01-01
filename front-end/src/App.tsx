import { useEffect, useRef, useState, type FormEvent } from "react";
import "./App.css";
import { ChallengeCapture, type ChallengeId } from "./Challenges";
import { ApiError, apiRequest } from "./api";
import { Gallery, Leaderboard } from "./Community";
import questionsData from "./data/questions.json";

const MUSIC_SRC = new URL(
  "./assets/La Diktatur x Shapat - NKWENDEM (Clip officiel) - La Diktatur.mp3",
  import.meta.url,
).href;
const MUSIC_START_SECONDS = 75;
const MUSIC_TARGET_VOLUME = 0.42;
const MUSIC_FADE_DURATION_MS = 3200;

type JoinedInfo = {
  groupCode: string;
  groupName: string;
  pseudo: string;
  consent: boolean;
  groupQuestions: GroupQuestion[];
  returning?: ResumeData;
};

type RankingEntry = {
  rank: number;
  pseudo: string;
  score: number;
};

type ResumeData = {
  score: number;
  rank: number | null;
  leaderboard: RankingEntry[];
  totalParticipants: number;
};

type GroupQuestion = {
  questionId: string;
  author: string;
  question: string;
};

type Question = {
  id: string;
  q: string;
  options: string[];
  answer: number;
  level: "facile" | "medium" | "group";
  author?: string;
};

type PhotoChallenge = {
  challengeId: ChallengeId;
  instruction: string;
  duration: number;
  target: string;
};

function createRandomQuestionQueue(groupQuestions: GroupQuestion[]): Question[] {
  const levels = questionsData.Questions.level;
  const easy = Object.entries(levels.facile).map(([key, item]) => ({
    id: `facile_${key}`,
    q: item.intitule,
    options: item.proposition,
    answer: item.answer,
    level: "facile" as const,
  }));
  const medium = Object.entries(levels.medium)
    .slice(0, 3)
    .map(([key, item]) => ({
      id: `medium_${key}`,
      q: item.intitule,
      options: item.proposition,
      answer: item.answer,
      level: "medium" as const,
    }));
  const custom = groupQuestions.map(item => ({
    id: `group_${item.questionId}`,
    q: item.question,
    options: [],
    answer: -1,
    level: "group" as const,
    author: item.author,
  }));
  const queue = [...easy, ...medium, ...custom];

  for (let index = queue.length - 1; index > 0; index -= 1) {
    const value = new Uint32Array(1);
    crypto.getRandomValues(value);
    const swapIndex = value[0] % (index + 1);
    [queue[index], queue[swapIndex]] = [queue[swapIndex], queue[index]];
  }
  return queue;
}

function createPhotoChallenges(): PhotoChallenge[] {
  const gestures = [
    { target: "Victory", instruction: "Fais le signe de la victoire devant la caméra." },
    { target: "Thumb_Up", instruction: "Montre ton pouce levé à la caméra." },
    { target: "Open_Palm", instruction: "Montre ta paume ouverte à la caméra." },
    { target: "Closed_Fist", instruction: "Montre ton poing fermé à la caméra." },
  ];
  const colors = ["rouge", "bleu", "vert", "jaune"];
  const randomIndex = (length: number) => {
    const value = new Uint32Array(1);
    crypto.getRandomValues(value);
    return value[0] % length;
  };
  const gesture = gestures[randomIndex(gestures.length)];
  const color = colors[randomIndex(colors.length)];
  return [
    {
      challengeId: "meme",
      instruction: "Imite le mème WhatsApp, puis tiens la pose pendant la capture.",
      duration: 5,
      target: "",
    },
    {
      challengeId: "gesture",
      instruction: gesture.instruction,
      duration: 5,
      target: gesture.target,
    },
    {
      challengeId: "object",
      instruction: `Montre un objet ${color} à la caméra.`,
      duration: 6,
      target: color,
    },
  ];
}

function TypingTitle() {
  const text = "HAPPY NEW YEAR 2027";
  const [displayed, setDisplayed] = useState("");
  useEffect(() => {
    let index = 0;
    const interval = window.setInterval(() => {
      index += 1;
      setDisplayed(text.slice(0, index));
      if (index >= text.length) window.clearInterval(interval);
    }, 62);
    return () => window.clearInterval(interval);
  }, []);
  return (
    <h1 className="typing-title" aria-label={text}>
      {displayed}<span className="cursor" aria-hidden="true" />
    </h1>
  );
}

function JoinForm({ onJoined, onClose }: { onJoined: (info: JoinedInfo) => void; onClose: () => void }) {
  const refCode = new URLSearchParams(window.location.search).get("ref")?.toUpperCase() || "";
  const [mode, setMode] = useState<"create" | "join">(refCode ? "join" : "create");
  const [pseudo, setPseudo] = useState("");
  const [groupName, setGroupName] = useState("");
  const [groupCode, setGroupCode] = useState(refCode);
  const [consent, setConsent] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setLoading(true);
    setError("");
    try {
      const payload = mode === "create"
        ? { pseudo, groupName, groupCode: null, consent }
        : { pseudo, groupName: null, groupCode, consent };
      const result = await apiRequest<{
        groupCode: string;
        groupName: string;
        groupQuestions?: GroupQuestion[];
      }>("/api/join", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      onJoined({
        groupCode: result.groupCode,
        groupName: result.groupName,
        pseudo,
        consent,
        groupQuestions: result.groupQuestions || [],
      });
    } catch (caught) {
      if (mode === "join" && caught instanceof ApiError && caught.status === 409) {
        try {
          const result = await apiRequest<{
            groupCode: string;
            groupName: string;
            score: number;
            rank: number | null;
            leaderboard: RankingEntry[];
            totalParticipants: number;
          }>("/api/resume", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ groupCode: groupCode.toUpperCase(), pseudo }),
          });
          onJoined({
            groupCode: result.groupCode,
            groupName: result.groupName,
            pseudo,
            consent,
            groupQuestions: [],
            returning: {
              score: result.score,
              rank: result.rank,
              leaderboard: result.leaderboard,
              totalParticipants: result.totalParticipants,
            },
          });
          return;
        } catch (resumeError) {
          setError(resumeError instanceof Error ? resumeError.message : "Impossible de retrouver cette partie.");
          return;
        }
      }
      setError(caught instanceof Error ? caught.message : "Impossible de rejoindre le groupe");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="join-form" onSubmit={onSubmit}>
      <button className="modal-close" type="button" onClick={onClose} aria-label="Fermer">×</button>
      <div className="join-heading">
        <p>MEMORY CLUB / 2027</p>
        <h2 id="join-title">Entre dans la soirée</h2>
      </div>
      <div className="mode-switch" aria-label="Mode du groupe">
        <button type="button" className={mode === "create" ? "active" : ""} onClick={() => setMode("create")}>Créer un groupe</button>
        <button type="button" className={mode === "join" ? "active" : ""} onClick={() => setMode("join")}>Rejoindre</button>
      </div>
      <label>
        <span>Ton pseudo</span>
        <input value={pseudo} onChange={event => setPseudo(event.target.value)} minLength={2} maxLength={20} required placeholder="Ex. Begin" />
      </label>
      {mode === "create" ? (
        <label>
          <span>Nom du groupe</span>
          <input value={groupName} onChange={event => setGroupName(event.target.value)} minLength={2} maxLength={30} required placeholder="Les amis" />
        </label>
      ) : (
        <label>
          <span>Code du groupe</span>
          <input value={groupCode} onChange={event => setGroupCode(event.target.value.toUpperCase())} minLength={6} maxLength={6} required placeholder="A3F9K2" />
        </label>
      )}
      <label className="consent-label">
        <input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} />
        <span>J’accepte que mes photos soient collectées et affichées dans la galerie du groupe.</span>
      </label>
      {error && <p className="form-error" role="alert">{error}</p>}
      <button className="primary-btn" type="submit" disabled={loading}>
        {loading ? "Chargement..." : mode === "create" ? "Créer la soirée" : "Rejoindre la soirée"}
      </button>
    </form>
  );
}

function Home({
  onJoined,
  onStart,
}: {
  onJoined: (info: JoinedInfo) => void;
  onStart: () => void;
}) {
  const [showForm, setShowForm] = useState(false);

  useEffect(() => {
    if (!showForm) return;
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") setShowForm(false);
    }
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [showForm]);

  return (
    <main className={showForm ? "home-page modal-open" : "home-page"}>
      <section className="hero-story">
        <TypingTitle />
        <p className="hero-subtitle">Tu es sortie avec toute les refs de 2026 ? Vérifions!!</p>
        <button className="start-btn" onClick={() => {
          onStart();
          setShowForm(true);
        }}>
          <span>Commencer</span><span aria-hidden="true">↗</span>
        </button>
      </section>
      {showForm && (
        <div className="join-modal-backdrop" role="presentation" onMouseDown={event => {
          if (event.target === event.currentTarget) setShowForm(false);
        }}>
          <div className="join-modal" role="dialog" aria-modal="true" aria-labelledby="join-title">
            <JoinForm onJoined={onJoined} onClose={() => setShowForm(false)} />
          </div>
        </div>
      )}
    </main>
  );
}

function QuizQuestion({
  question,
  onAnswer,
  disabled,
}: {
  question: Question;
  onAnswer: (answer: number | string) => void;
  disabled: boolean;
}) {
  return (
    <div className="quiz-question">
      <p className="question-kicker">
        {question.level === "group" ? `QUESTION DU GROUPE · ${question.author}` : "Choisis ta réponse"}
      </p>
      <h2>{question.q}</h2>
      {question.level === "group" ? (
        <form className="group-question-answer" onSubmit={event => {
          event.preventDefault();
          const form = event.currentTarget;
          const answer = new FormData(form).get("answer")?.toString().trim() || "";
          if (answer) onAnswer(answer);
        }}>
          <label>
            <span>Ta réponse</span>
            <input name="answer" maxLength={200} required disabled={disabled} placeholder="Écris ta réponse…" />
          </label>
          <button className="primary-btn" type="submit" disabled={disabled}>Valider ma réponse</button>
        </form>
      ) : (
        <div className="options-grid">
          {question.options.map((option, index) => (
            <button
              key={option}
              type="button"
              className="option-btn"
              onClick={() => onAnswer(index)}
              disabled={disabled}
            >
              <span>{String(index + 1).padStart(2, "0")}</span>
              <strong>{option}</strong>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function Quiz({
  joined,
  queue,
  onFinish,
}: {
  joined: JoinedInfo;
  queue: Question[];
  onFinish: (score: number) => void;
}) {
  const [current, setCurrent] = useState(0);
  const [score, setScore] = useState(0);
  const [feedback, setFeedback] = useState("");
  const [disabled, setDisabled] = useState(false);
  const [activeChallenge, setActiveChallenge] = useState<number | null>(null);
  const [challenges, setChallenges] = useState<PhotoChallenge[]>([]);

  function advanceChallenge() {
    if (activeChallenge === null) return;
    const finishedChallenge = activeChallenge;
    setActiveChallenge(null);
    if (finishedChallenge === challenges.length - 1) {
      onFinish(score);
    } else {
      setCurrent(finishedChallenge === 0 ? 2 : 4);
    }
  }

  async function answer(answerValue: number | string) {
    if (disabled) return;
    if (challenges.length === 0) setChallenges(createPhotoChallenges());
    setDisabled(true);
    setFeedback("");
    const question = queue[current];
    let saved = false;
    try {
      const result = await apiRequest<{
        correct: boolean | null;
        correctAnswer: number | string;
        explanation: string;
        score: number;
      }>("/api/answers", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          groupCode: joined.groupCode,
          pseudo: joined.pseudo,
          questionId: question.id,
          ...(question.level === "group"
            ? { answerText: String(answerValue) }
            : { answer: Number(answerValue) }),
          level: question.level,
        }),
      });
      setScore(result.score);
      setFeedback(result.correct === null
        ? `Réponse enregistrée — ${result.explanation}`
        : result.correct
          ? `Bonne réponse — ${result.explanation}`
          : `Pas tout à fait — ${result.explanation}`);
      saved = true;
    } catch (caught) {
      setFeedback(caught instanceof Error ? caught.message : "Réponse impossible");
    }

    window.setTimeout(() => {
      if (!saved) {
        setDisabled(false);
        return;
      }
      setFeedback("");
      setDisabled(false);
      if (current === 1) {
        setActiveChallenge(0);
      } else if (current === 3) {
        setActiveChallenge(1);
      } else if (current === queue.length - 1) {
        setActiveChallenge(2);
      } else {
        setCurrent(value => value + 1);
      }
    }, 2200);
  }

  if (activeChallenge !== null) {
    const challenge = challenges[activeChallenge];
    if (!challenge) return null;
    return (
      <main className="quiz-page">
        <header className="story-nav">
          <span>{joined.groupName}</span>
          <span>DÉFI PHOTO · 0{activeChallenge + 1} / 03</span>
        </header>
        {joined.consent ? (
          <ChallengeCapture
            {...challenge}
            groupCode={joined.groupCode}
            pseudo={joined.pseudo}
            onComplete={advanceChallenge}
            onSkip={advanceChallenge}
          />
        ) : (
          <section className="challenge-page">
            <div className="challenge-card">
              <p className="question-kicker">Défi photo passé</p>
              <h2>Tu n’as pas consenti aux photos.</h2>
              <p>Pas de photo enregistrée. La soirée continue !</p>
              <button className="primary-btn" type="button" onClick={advanceChallenge}>Continuer</button>
            </div>
          </section>
        )}
        <footer className="story-footer"><span>02</span><span>DÉFI PHOTO</span></footer>
      </main>
    );
  }

  const question = queue[current];

  return (
    <main className="quiz-page">
      <header className="story-nav">
        <span>{joined.groupName}</span>
        <span>{String(current + 1).padStart(2, "0")} / {String(queue.length).padStart(2, "0")}</span>
      </header>
      <section className="quiz-layout">
        <aside className="quiz-aside">
          <span>ÉPREUVE</span>
          <strong>{String(current + 1).padStart(2, "0")}</strong>
          <div className="progress-track">
            <div style={{ width: `${((current + 1) / queue.length) * 100}%` }} />
          </div>
          <p>{joined.pseudo}</p>
          <p className="score-mark">{score} pts</p>
        </aside>
        <QuizQuestion question={question} onAnswer={answer} disabled={disabled} />
      </section>
      {feedback && <div className="feedback" role="status">{feedback}</div>}
      <footer className="story-footer"><span>02</span><span>QUIZ</span></footer>
    </main>
  );
}

function Final({
  joined,
  score,
  onRestart,
  onGallery,
  onLeaderboard,
}: {
  joined: JoinedInfo;
  score: number;
  onRestart: () => void;
  onGallery: () => void;
  onLeaderboard: () => void;
}) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [shareLink, setShareLink] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [copied, setCopied] = useState(false);
  const [bonusAwarded, setBonusAwarded] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setLoading(true);
    setError("");
    try {
      const result = await apiRequest<{ shareLink: string; points: number }>("/api/final-question", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          groupCode: joined.groupCode,
          pseudo: joined.pseudo,
          question,
          answer,
        }),
      });
      setShareLink(result.shareLink);
      setBonusAwarded(result.points > 0);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Impossible d’enregistrer la question");
    } finally {
      setLoading(false);
    }
  }

  async function copyLink() {
    await navigator.clipboard.writeText(shareLink);
    setCopied(true);
  }

  return (
    <main className="final-page">
      <header className="story-nav">
        <span>{joined.groupName}</span>
        <span>FINALE</span>
      </header>
      <section className="final-layout">
        <div className="final-copy">
          <p className="edition-note">DERNIÈRE ÉPREUVE</p>
          <h1>Pose une question<br />à tes amis.</h1>
          <p>Ils ne connaissent peut-être pas ta réponse. C’est justement là que commence la vraie conversation.</p>
          <div className="final-score"><span>TON SCORE</span><strong>{score + (bonusAwarded ? 4 : 0)}</strong></div>
        </div>
        <div className="final-card">
          {!shareLink ? (
            <form onSubmit={submit}>
              <label>
                <span>Ta question</span>
                <textarea value={question} onChange={event => setQuestion(event.target.value)} minLength={10} maxLength={200} required placeholder="Quel est mon langage préféré ?" />
              </label>
              <label>
                <span>Ta réponse <em>facultative</em></span>
                <input value={answer} onChange={event => setAnswer(event.target.value)} maxLength={200} placeholder="Python" />
              </label>
              {error && <p className="form-error" role="alert">{error}</p>}
              <button className="primary-btn" type="submit" disabled={loading}>
                {loading ? "Enregistrement..." : "Créer le lien de partage"}
              </button>
            </form>
          ) : (
            <div className="share-result">
              <p className="edition-note">LIEN PRÊT</p>
              <h2>Ta question est en ligne.</h2>
              <div className="share-box">
                <input readOnly value={shareLink} aria-label="Lien de partage" />
                <button type="button" onClick={copyLink}>{copied ? "Copié" : "Copier"}</button>
              </div>
              <div className="final-navigation">
                <button className="primary-btn" type="button" onClick={onGallery}>Voir la galerie</button>
                <button className="outline-btn" type="button" onClick={onLeaderboard}>Voir le classement</button>
              </div>
              <button className="text-btn" type="button" onClick={onRestart}>Revenir au début ↗</button>
            </div>
          )}
        </div>
      </section>
      <footer className="story-footer"><span>03</span><span>MÉMOIRE</span></footer>
    </main>
  );
}

function ReturningFinal({
  joined,
  returning,
  onGallery,
  onRestart,
}: {
  joined: JoinedInfo;
  returning: ResumeData;
  onGallery: () => void;
  onRestart: () => void;
}) {
  const topEntries = returning.leaderboard.slice(0, 10);
  const ownEntry = returning.rank && returning.rank > 10
    ? returning.leaderboard[returning.rank - 1]
    : null;
  const displayedEntries = ownEntry ? [...topEntries, ownEntry] : topEntries;

  return (
    <main className="final-page">
      <header className="story-nav">
        <span>{joined.groupName}</span>
        <span>TA PARTIE</span>
      </header>
      <section className="final-layout">
        <div className="final-copy">
          <p className="edition-note">BON RETOUR</p>
          <h1>Tu as déjà<br />joué cette partie.</h1>
          <p>Ton score et ton classement sont conservés. Le quiz ne sera pas rejoué.</p>
          <div className="final-score">
            <span>TON SCORE</span>
            <strong>{returning.score}</strong>
          </div>
          <p className="returning-rank">
            {returning.rank ? `RANG ${returning.rank}` : "Pas encore classé"}
          </p>
        </div>
        <div className="final-card returning-card">
          <div>
            <p className="edition-note">CLASSEMENT DU GROUPE</p>
            <h2>{returning.totalParticipants} participant{ returning.totalParticipants === 1 ? "" : "s"}</h2>
          </div>
          {displayedEntries.length > 0 ? (
            <ol className="returning-ranking">
              {displayedEntries.map(entry => (
                <li className={entry.pseudo === joined.pseudo ? "current-player" : ""} key={entry.pseudo}>
                  <span>#{entry.rank} · {entry.pseudo}</span>
                  <strong>{entry.score} pts</strong>
                </li>
              ))}
            </ol>
          ) : (
            <p className="muted-copy">Aucun score enregistré pour le moment.</p>
          )}
          <div className="final-navigation">
            <button className="primary-btn" type="button" onClick={onGallery}>Voir la galerie</button>
            <button className="outline-btn" type="button" onClick={onRestart}>Revenir au début ↗</button>
          </div>
        </div>
      </section>
      <footer className="story-footer"><span>03</span><span>RÉSULTATS</span></footer>
    </main>
  );
}

function App() {
  const [screen, setScreen] = useState<"home" | "quiz" | "final" | "returning" | "gallery" | "leaderboard">("home");
  const [joined, setJoined] = useState<JoinedInfo | null>(null);
  const [score, setScore] = useState(0);
  const [questionQueue, setQuestionQueue] = useState<Question[]>([]);
  const [musicStarted, setMusicStarted] = useState(false);
  const [musicEnabled, setMusicEnabled] = useState(false);
  const musicRef = useRef<HTMLAudioElement>(null);
  const musicStartedRef = useRef(false);
  const fadeIntervalRef = useRef<number | null>(null);

  useEffect(() => () => {
    if (fadeIntervalRef.current !== null) window.clearInterval(fadeIntervalRef.current);
  }, []);

  function startMusic() {
    const audio = musicRef.current;
    if (!audio || musicStartedRef.current) return;
    musicStartedRef.current = true;
    setMusicStarted(true);
    audio.volume = 0;

    const beginAtRequestedPosition = () => {
      audio.removeEventListener("loadedmetadata", beginAtRequestedPosition);
      audio.currentTime = audio.duration > MUSIC_START_SECONDS
        ? MUSIC_START_SECONDS
        : 0;
      const fadeStart = performance.now();
      fadeIntervalRef.current = window.setInterval(() => {
        const progress = Math.min(1, (performance.now() - fadeStart) / MUSIC_FADE_DURATION_MS);
        audio.volume = MUSIC_TARGET_VOLUME * progress;
        if (progress === 1 && fadeIntervalRef.current !== null) {
          window.clearInterval(fadeIntervalRef.current);
          fadeIntervalRef.current = null;
        }
      }, 80);
      setMusicEnabled(true);
    };

    audio.addEventListener("loadedmetadata", beginAtRequestedPosition, { once: true });
    void audio.play().catch(() => {
      audio.removeEventListener("loadedmetadata", beginAtRequestedPosition);
      musicStartedRef.current = false;
      setMusicStarted(false);
      setMusicEnabled(false);
    });
    if (audio.readyState >= HTMLMediaElement.HAVE_METADATA) beginAtRequestedPosition();
  }

  function toggleMusic() {
    const audio = musicRef.current;
    if (!audio || !musicStartedRef.current) return;
    audio.muted = !audio.muted;
    setMusicEnabled(!audio.muted);
  }

  function restart() {
    setJoined(null);
    setScore(0);
    setQuestionQueue([]);
    setScreen("home");
  }

  let page = (
    <Home
      onStart={startMusic}
      onJoined={info => {
        setJoined(info);
        if (info.returning) {
          setScore(info.returning.score);
          setScreen("returning");
        } else {
          setQuestionQueue(createRandomQuestionQueue(info.groupQuestions));
          setScreen("quiz");
        }
      }}
    />
  );
  if (screen === "quiz" && joined) {
    page = <Quiz
      joined={joined}
      queue={questionQueue}
      onFinish={finalScore => {
        setScore(finalScore);
        setScreen("final");
      }}
    />;
  } else if (screen === "final" && joined) {
    page = <Final
      joined={joined}
      score={score}
      onRestart={restart}
      onGallery={() => setScreen("gallery")}
      onLeaderboard={() => setScreen("leaderboard")}
    />;
  } else if (screen === "returning" && joined?.returning) {
    page = <ReturningFinal
      joined={joined}
      returning={joined.returning}
      onRestart={restart}
      onGallery={() => setScreen("gallery")}
    />;
  } else if (screen === "gallery" && joined) {
    page = <Gallery
      groupCode={joined.groupCode}
      groupName={joined.groupName}
      pseudo={joined.pseudo}
      onLeaderboard={() => setScreen("leaderboard")}
    />;
  } else if (screen === "leaderboard" && joined) {
    page = <Leaderboard
      groupCode={joined.groupCode}
      groupName={joined.groupName}
      pseudo={joined.pseudo}
      onGallery={() => setScreen("gallery")}
    />;
  }
  return (
    <div className="app-shell">
      <audio ref={musicRef} src={MUSIC_SRC} preload="none" />
      {page}
      {musicStarted && (
        <button
          className="music-toggle"
          type="button"
          aria-label={musicEnabled ? "Couper la musique" : "Réactiver la musique"}
          onClick={toggleMusic}
        >
          <span aria-hidden="true">♫</span> SON {musicEnabled ? "ACTIVÉ" : "COUPÉ"}
        </button>
      )}
    </div>
  );
}

export default App;