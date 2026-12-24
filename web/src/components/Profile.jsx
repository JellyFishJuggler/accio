export default function Profile({ profile, onLogout }) {
  if (!profile) return null;
  const allergens = (Array.isArray(profile.allergens) ? profile.allergens : []).join(", ") || "none";
  return (
    <aside className="panel profile">
      <h2>Profile</h2>
      <dl>
        <dt>Email</dt>
        <dd>{profile.email}</dd>
        <dt>Address</dt>
        <dd>{profile.address}</dd>
        <dt>City</dt>
        <dd>{profile.city}</dd>
        <dt>Diet</dt>
        <dd>{profile.diet}</dd>
        <dt>Allergens</dt>
        <dd>{allergens}</dd>
        <dt>Budget</dt>
        <dd>{profile.default_budget != null ? `Rs ${profile.default_budget}` : "not set"}</dd>
      </dl>
      <button type="button" className="secondary" onClick={onLogout}>
        Log out
      </button>
    </aside>
  );
}
