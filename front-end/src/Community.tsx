import { useCallback, useEffect, useState, type FormEvent } from "react";
import { apiRequest } from "./api";

type JoinedInfo = {
  groupCode: string;
  groupName: string;
  pseudo: string;
};

type ReviewEntry = {
  reviewId: string;
  pseudo: string;
  review: string;
  imageId: string;
  createdAt: string;
};

type GalleryImage = {
  imageId: string;
  pseudo: string;
  challengeId: string;
  challengeResult: string;
  challengeDetail: string;
  createdAt: string;
  url: string;
};

type GroupQuestionEntry = {
  questionId: string;
  author: string;
  question: string;
  responses?: { pseudo: string; answer: string }[];
};

type GalleryData = {
  groupName: string;
  images: GalleryImage[];
  imagesTotal: number;
  nextOffset: number;
  hasMore: boolean;
  reviews: ReviewEntry[];
  reviewsTotal: number;
  nextReviewsOffset: number;
  hasMoreReviews: boolean;
  myReviewCount: number;
  friendQuestion: GroupQuestionEntry | null;
  friendQuestions?: GroupQuestionEntry[];
  friendQuestionsTotal: number;
  nextQuestionOffset: number;
  hasMoreFriendQuestions: boolean;
};

type GalleryRequestOptions = {
  imageOffset?: number;
  imageLimit?: number;
  reviewsOffset?: number;
  reviewsLimit?: number;
  questionsOffset?: number;
  questionsLimit?: number;
};

type RankingEntry = {
  rank: number;
  pseudo: string;
  score: number;
};

type LeaderboardData = {
  groupCode: string;
  groupName: string;
  leaderboard: RankingEntry[];
  totalParticipants: number;
};

function formatDate(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "À l’instant";
  return new Intl.DateTimeFormat("fr-FR", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

function challengeName(id: string) {
  const names: Record<string, string> = {
    meme: "Mème WhatsApp",
    sticker: "Mème WhatsApp",
    gesture: "Geste",
    object: "Objet",
  };
  return names[id] || "Défi photo";
}

function resultName(result: string) {
  if (result === "success") return "Réussi";
  if (result === "fail") return "À refaire";
  if (result === "unanalyzed") return "Sans analyse";
  return "Sauvegardé";
}

function ReviewForm({
  groupCode,
  pseudo,
  reviewCount,
  onAdded,
  onCancel,
}: {
  groupCode: string;
  pseudo: string;
  reviewCount: number;
  onAdded: (review: ReviewEntry) => void;
  onCancel: () => void;
}) {
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      const result = await apiRequest<{ reviewId: string; createdAt: string }>("/api/review", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ groupCode, pseudo, review: text }),
      });
      onAdded({
        reviewId: result.reviewId,
        createdAt: result.createdAt,
        pseudo,
        review: text,
        imageId: "",
      });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Impossible d’envoyer cet avis.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className="review-form" onSubmit={submit}>
      <div className="review-form-heading">
        <div>
          <p className="question-kicker">MOT DU GROUPE</p>
          <span>Avis déposés : {reviewCount}/5</span>
        </div>
        <button className="review-cancel" type="button" onClick={onCancel} aria-label="Fermer le formulaire">×</button>
      </div>
      <label className="visually-hidden" htmlFor="review-message">Ton avis</label>
      <textarea
        id="review-message"
        value={text}
        onChange={event => setText(event.target.value)}
        maxLength={500}
        minLength={1}
        required
        placeholder="Un mot, une blague ou un souvenir à garder…"
      />
      <div className="review-form-actions">
        <span>{text.length}/500</span>
        <button className="primary-btn" type="submit" disabled={loading || reviewCount >= 5}>
          {loading ? "Envoi…" : "Déposer mon avis"}
        </button>
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
    </form>
  );
}

function PhotoBubble({
  image,
  index,
}: {
  image: GalleryImage;
  index: number;
}) {
  const [imageFailed, setImageFailed] = useState(!image.url);
  return (
    <article
      className="gallery-photo"
      style={{ animationDelay: `${Math.min(index, 8) * 55}ms` }}
    >
      <div className="gallery-photo-orb">
        {!imageFailed ? (
          <img
            src={image.url}
            alt={`Photo du défi ${challengeName(image.challengeId)} par ${image.pseudo}`}
            loading="lazy"
            decoding="async"
            fetchPriority="low"
            onError={() => setImageFailed(true)}
          />
        ) : (
          <div className="gallery-photo-placeholder">
            <span aria-hidden="true">✦</span>
            <small>PHOTO<br />INDISPONIBLE</small>
          </div>
        )}
      </div>
      <div className="gallery-photo-meta">
        <p className="gallery-author">{image.pseudo}</p>
        <p>{challengeName(image.challengeId)} <span>·</span> {resultName(image.challengeResult)}</p>
        <time dateTime={image.createdAt}>{formatDate(image.createdAt)}</time>
        {image.challengeDetail && <p className="gallery-detail">{image.challengeDetail}</p>}
      </div>
    </article>
  );
}

export function Gallery({
  groupCode,
  groupName,
  pseudo,
  onLeaderboard,
}: JoinedInfo & { onLeaderboard: () => void }) {
  const [gallery, setGallery] = useState<GalleryData | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadingMoreReviews, setLoadingMoreReviews] = useState(false);
  const [loadingMoreQuestions, setLoadingMoreQuestions] = useState(false);
  const [error, setError] = useState("");
  const [reviewFormOpen, setReviewFormOpen] = useState(false);
  const reviewCount = gallery?.myReviewCount || 0;

  const fetchGallery = useCallback((options: GalleryRequestOptions = {}) => {
    const params = new URLSearchParams({
      code: groupCode,
      pseudo,
      offset: String(options.imageOffset ?? 0),
      limit: String(options.imageLimit ?? 12),
      reviewsOffset: String(options.reviewsOffset ?? 0),
      reviewsLimit: String(options.reviewsLimit ?? 50),
      questionsOffset: String(options.questionsOffset ?? 0),
      questionsLimit: String(options.questionsLimit ?? 10),
    });
    return apiRequest<GalleryData>(`/api/gallery?${params.toString()}`);
  }, [groupCode, pseudo]);

  const loadGallery = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const result = await fetchGallery();
      setGallery(result);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "La galerie ne peut pas être chargée.");
    } finally {
      setLoading(false);
    }
  }, [fetchGallery]);

  const loadMore = useCallback(async () => {
    if (!gallery?.hasMore || loadingMore) return;
    setLoadingMore(true);
    setError("");
    try {
      const result = await fetchGallery({
        imageOffset: gallery.nextOffset,
        reviewsLimit: 0,
        questionsLimit: 0,
      });
      setGallery(current => current
        ? {
          ...result,
          images: [...current.images, ...result.images],
          reviews: current.reviews,
          nextReviewsOffset: current.nextReviewsOffset,
          hasMoreReviews: current.hasMoreReviews,
          friendQuestions: current.friendQuestions,
          nextQuestionOffset: current.nextQuestionOffset,
          hasMoreFriendQuestions: current.hasMoreFriendQuestions,
        }
        : result);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Les photos suivantes ne peuvent pas être chargées.");
    } finally {
      setLoadingMore(false);
    }
  }, [fetchGallery, gallery, loadingMore]);

  const loadMoreReviews = useCallback(async () => {
    if (!gallery?.hasMoreReviews || loadingMoreReviews) return;
    setLoadingMoreReviews(true);
    setError("");
    try {
      const result = await fetchGallery({
        imageLimit: 1,
        reviewsOffset: gallery.nextReviewsOffset,
        questionsLimit: 0,
      });
      setGallery(current => current
        ? {
          ...current,
          reviews: [
            ...current.reviews,
            ...result.reviews.filter(review =>
              !current.reviews.some(existing => existing.reviewId === review.reviewId),
            ),
          ],
          reviewsTotal: result.reviewsTotal,
          nextReviewsOffset: result.nextReviewsOffset,
          hasMoreReviews: result.hasMoreReviews,
          myReviewCount: result.myReviewCount,
        }
        : result);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Les avis suivants ne peuvent pas être chargés.");
    } finally {
      setLoadingMoreReviews(false);
    }
  }, [fetchGallery, gallery, loadingMoreReviews]);

  const loadMoreQuestions = useCallback(async () => {
    if (!gallery?.hasMoreFriendQuestions || loadingMoreQuestions) return;
    setLoadingMoreQuestions(true);
    setError("");
    try {
      const result = await fetchGallery({
        imageLimit: 1,
        reviewsLimit: 0,
        questionsOffset: gallery.nextQuestionOffset,
      });
      setGallery(current => current
        ? {
          ...current,
          friendQuestions: [
            ...(current.friendQuestions || []),
            ...(result.friendQuestions || []),
          ],
          friendQuestionsTotal: result.friendQuestionsTotal,
          nextQuestionOffset: result.nextQuestionOffset,
          hasMoreFriendQuestions: result.hasMoreFriendQuestions,
        }
        : result);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Les questions suivantes ne peuvent pas être chargées.");
    } finally {
      setLoadingMoreQuestions(false);
    }
  }, [fetchGallery, gallery, loadingMoreQuestions]);

  useEffect(() => {
    let active = true;
    fetchGallery()
      .then(result => {
        if (active) setGallery(result);
      })
      .catch(caught => {
        if (active) setError(caught instanceof Error ? caught.message : "La galerie ne peut pas être chargée.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [fetchGallery]);

  function openReview() {
    setReviewFormOpen(true);
  }

  function addReview(review: ReviewEntry) {
    setGallery(current => current
      ? {
        ...current,
        reviews: [...current.reviews, review],
        reviewsTotal: current.reviewsTotal + 1,
        myReviewCount: current.myReviewCount + 1,
      }
      : current);
    setReviewFormOpen(false);
  }

  return (
    <main className="community-page gallery-page">
      <header className="story-nav">
        <span>{gallery?.groupName || groupName}</span>
        <button className="nav-action" type="button" onClick={onLeaderboard}>Classement <span aria-hidden="true">↗</span></button>
      </header>
      <section className="community-content">
        <div className="community-heading">
          <div>
            <p className="edition-note">ALBUM DU GROUPE · {groupCode}</p>
            <h1>Les instants<br />qu’on garde.</h1>
          </div>
          <button className="outline-btn refresh-btn" type="button" onClick={() => void loadGallery()} disabled={loading || loadingMore}>
            {loading ? "Chargement…" : "Rafraîchir ↻"}
          </button>
        </div>

        {error && (
          <div className="community-error" role="alert">
            <p>{error}</p>
            <button className="outline-btn" type="button" onClick={() => void loadGallery()}>Réessayer</button>
          </div>
        )}

        {loading && !gallery ? (
          <div className="gallery-skeleton" aria-label="Chargement de la galerie">
            {[0, 1, 2].map(item => <div className="skeleton-bubble" key={item} />)}
          </div>
        ) : !error && gallery && (
          <>
            {(gallery.friendQuestions?.length
              ? gallery.friendQuestions
              : gallery.friendQuestion
                ? [{ ...gallery.friendQuestion, questionId: gallery.friendQuestion.questionId || "legacy" }]
                : []
            ).map(question => (
              <aside className="friend-question" key={question.questionId}>
                <p className="question-kicker">QUESTION BONUS · {question.author}</p>
                <h2>{question.question}</h2>
                <div className="friend-question-responses">
                  <p className="question-kicker">RÉPONSES · {question.responses?.length || 0}</p>
                  {question.responses?.length ? (
                    <ul>
                      {question.responses.map(response => (
                        <li key={response.pseudo}>
                          <strong>{response.pseudo}</strong>
                          <span>{response.answer}</span>
                        </li>
                      ))}
                    </ul>
                  ) : <p className="muted-copy">Aucune réponse pour le moment.</p>}
                </div>
              </aside>
            ))}
            {gallery.hasMoreFriendQuestions && (
              <button
                className="outline-btn gallery-load-more"
                type="button"
                onClick={() => void loadMoreQuestions()}
                disabled={loadingMoreQuestions}
              >
                {loadingMoreQuestions ? "Chargement…" : "Voir plus de questions"}
              </button>
            )}
            {gallery.images.length === 0 ? (
              <div className="gallery-empty">
                <span aria-hidden="true">✦</span>
                <h2>Aucune photo pour le moment.</h2>
                <p>Les prochains défis feront apparaître les premiers souvenirs.</p>
              </div>
            ) : (
              <div className="gallery-list">
                {gallery.images.map((image, index) => (
                  <PhotoBubble
                    key={`${image.imageId}-${image.url}`}
                    image={image}
                    index={index}
                  />
                ))}
              </div>
            )}
            {gallery.hasMore && (
              <button
                className="outline-btn gallery-load-more"
                type="button"
                onClick={() => void loadMore()}
                disabled={loadingMore}
              >
                {loadingMore ? "Chargement…" : `Voir plus de photos (${gallery.images.length}/${gallery.imagesTotal})`}
              </button>
            )}
            {reviewFormOpen && (
              <ReviewForm
                key="general"
                groupCode={groupCode}
                pseudo={pseudo}
                reviewCount={reviewCount}
                onAdded={addReview}
                onCancel={() => setReviewFormOpen(false)}
              />
            )}
            <section className="general-reviews">
              <div className="general-reviews-heading">
                <div>
                  <p className="question-kicker">LE LIVRE D’OR</p>
                  <h2>Les mots laissés.</h2>
                </div>
                <button className="outline-btn" type="button" onClick={() => openReview()} disabled={reviewCount >= 5}>
                  {reviewCount >= 5 ? "Limite atteinte" : "Écrire un mot"}
                </button>
              </div>
              <div className="general-review-list">
                {gallery.reviews.filter(review => !review.imageId).map(review => (
                  <article className="general-review" key={review.reviewId}>
                    <p>“{review.review}”</p>
                    <div><strong>{review.pseudo}</strong><time dateTime={review.createdAt}>{formatDate(review.createdAt)}</time></div>
                  </article>
                ))}
                {gallery.reviews.every(review => review.imageId) && !gallery.hasMoreReviews && (
                  <p className="muted-copy">Pas encore de mot dans le livre d’or.</p>
                )}
              </div>
              {gallery.hasMoreReviews && (
                <button
                  className="outline-btn gallery-load-more"
                  type="button"
                  onClick={() => void loadMoreReviews()}
                  disabled={loadingMoreReviews}
                >
                  {loadingMoreReviews ? "Chargement…" : "Voir plus de mots"}
                </button>
              )}
            </section>
          </>
        )}
      </section>
      <footer className="story-footer"><span>04</span><span>GALERIE</span></footer>
    </main>
  );
}

type AdminStats = {
  totalUsers: number;
  totalGroups: number;
  totalReviews: number;
  reviews: Array<ReviewEntry & { groupCode: string; groupName: string }>;
};

export function AdminPage() {
  const [token, setToken] = useState("");
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function loadStats(event: FormEvent) {
    event.preventDefault();
    setLoading(true);
    setError("");
    try {
      const result = await apiRequest<AdminStats>("/api/admin/stats", {
        headers: { Authorization: `Bearer ${token}` },
      });
      setStats(result);
    } catch (caught) {
      setStats(null);
      setError(caught instanceof Error ? caught.message : "Impossible de charger le tableau de bord.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="community-page admin-page">
      <header className="story-nav"><span>MEMORY CLUB · ADMIN</span></header>
      <section className="community-content">
        <div className="community-heading">
          <div>
            <p className="edition-note">ESPACE PRIVÉ</p>
            <h1>Vue<br />d’ensemble.</h1>
          </div>
        </div>
        <form className="admin-access-form" onSubmit={loadStats}>
          <label>
            <span>Secret administrateur</span>
            <input
              type="password"
              value={token}
              onChange={event => setToken(event.target.value)}
              autoComplete="current-password"
              required
            />
          </label>
          <button className="primary-btn" type="submit" disabled={loading}>
            {loading ? "Chargement…" : "Ouvrir le tableau"}
          </button>
          {stats && <button className="outline-btn" type="button" onClick={() => setStats(null)}>Verrouiller</button>}
        </form>
        {error && <div className="community-error" role="alert"><p>{error}</p></div>}
        {stats && (
          <>
            <div className="admin-stat-grid">
              <article className="admin-stat"><span>UTILISATEURS UNIQUES</span><strong>{stats.totalUsers}</strong></article>
              <article className="admin-stat"><span>GROUPES</span><strong>{stats.totalGroups}</strong></article>
              <article className="admin-stat"><span>AVIS</span><strong>{stats.totalReviews}</strong></article>
            </div>
            <section className="admin-reviews">
              <div className="general-reviews-heading">
                <div>
                  <p className="question-kicker">RETOURS DE LA COMMUNAUTÉ</p>
                  <h2>Les avis déposés.</h2>
                </div>
              </div>
              {stats.reviews.length ? (
                <div className="admin-review-list">
                  {stats.reviews.map(review => (
                    <article className="admin-review" key={`${review.groupCode}-${review.reviewId}`}>
                      <p>“{review.review}”</p>
                      <div>
                        <strong>{review.pseudo}</strong>
                        <span>{review.groupName} · {review.groupCode}{review.imageId ? " · avis photo archivé" : ""}</span>
                        <time dateTime={review.createdAt}>{formatDate(review.createdAt)}</time>
                      </div>
                    </article>
                  ))}
                </div>
              ) : <p className="muted-copy">Aucun avis pour le moment.</p>}
            </section>
          </>
        )}
      </section>
      <footer className="story-footer"><span>ADMIN</span><span>TABLEAU DE BORD</span></footer>
    </main>
  );
}

export function Leaderboard({
  groupCode,
  groupName,
  pseudo,
  onGallery,
}: JoinedInfo & { onGallery: () => void }) {
  const [data, setData] = useState<LeaderboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const fetchLeaderboard = useCallback(() =>
    apiRequest<LeaderboardData>(`/api/leaderboard?code=${encodeURIComponent(groupCode)}`),
  [groupCode]);

  const loadLeaderboard = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const result = await fetchLeaderboard();
      setData(result);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Le classement ne peut pas être chargé.");
    } finally {
      setLoading(false);
    }
  }, [fetchLeaderboard]);

  useEffect(() => {
    let active = true;
    const refresh = () => {
      fetchLeaderboard()
        .then(result => {
          if (active) setData(result);
        })
        .catch(caught => {
          if (active) setError(caught instanceof Error ? caught.message : "Le classement ne peut pas être chargé.");
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    };
    refresh();
    const timer = window.setInterval(refresh, 30000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [fetchLeaderboard]);

  return (
    <main className="community-page leaderboard-page">
      <header className="story-nav">
        <span>{data?.groupName || groupName}</span>
        <button className="nav-action" type="button" onClick={onGallery}>Galerie <span aria-hidden="true">↗</span></button>
      </header>
      <section className="community-content leaderboard-content">
        <div className="community-heading">
          <div>
            <p className="edition-note">LE GROUPE · {groupCode}</p>
            <h1>Qui connaît<br />le mieux ?</h1>
          </div>
          <div className="leaderboard-tools">
            <span>{data?.totalParticipants ?? 0} participants</span>
            <button className="outline-btn refresh-btn" type="button" onClick={() => void loadLeaderboard()} disabled={loading}>
              {loading ? "Actualisation…" : "Rafraîchir ↻"}
            </button>
          </div>
        </div>
        {error && (
          <div className="community-error" role="alert">
            <p>{error}</p>
            <button className="outline-btn" type="button" onClick={() => void loadLeaderboard()}>Réessayer</button>
          </div>
        )}
        {loading && !data ? (
          <div className="leaderboard-skeleton" aria-label="Chargement du classement">
            {[0, 1, 2, 3].map(item => <div className="skeleton-row" key={item} />)}
          </div>
        ) : !error && data && (
          data.leaderboard.length === 0 ? (
            <div className="gallery-empty">
              <h2>Le classement attend ses premiers points.</h2>
              <p>Répondez aux questions pour y entrer.</p>
            </div>
          ) : (
            <ol className="leaderboard-list">
              {data.leaderboard.map(entry => (
                <li
                  className={`leaderboard-entry ${entry.rank <= 3 ? `rank-${entry.rank}` : "rank-other"}${entry.pseudo === pseudo ? " current-player" : ""}`}
                  key={entry.pseudo}
                >
                  <span className="leader-rank">{entry.rank <= 3 ? ["", "♛", "Ⅱ", "Ⅲ"][entry.rank] : String(entry.rank).padStart(2, "0")}</span>
                  <div className="leader-player">
                    <strong>{entry.pseudo}</strong>
                    {entry.pseudo === pseudo && <span>TOI</span>}
                  </div>
                  <strong className="leader-score">{entry.score}<small> pts</small></strong>
                </li>
              ))}
            </ol>
          )
        )}
      </section>
      <footer className="story-footer"><span>05</span><span>CLASSEMENT</span></footer>
    </main>
  );
}
