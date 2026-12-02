/**
 * A key that tells the subjects of the different types apart, like
 * `auth.User:4` and `baserow_enterprise.Team:4`.
 */
export function teamSubjectKey(subject) {
  return `${subject.subject_type}:${subject.subject_id}`
}
