// The `nocookie` domain doesn't set any tracking cookies until the visitor actually
// starts playing a video.
const PLAYER_HOST = 'https://www.youtube-nocookie.com'

/**
 * Returns the embed URL of the video that is played in an iframe. Nothing is requested
 * from YouTube until the iframe is rendered, so it must only be rendered after an
 * explicit user action.
 */
export function getYouTubeEmbedUrl(videoId) {
  const params = new URLSearchParams({
    autoplay: '1',
    rel: '0',
    modestbranding: '1',
  })
  return `${PLAYER_HOST}/embed/${encodeURIComponent(videoId)}?${params}`
}
