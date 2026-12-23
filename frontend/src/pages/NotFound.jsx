import { Link, useLocation } from "react-router-dom";
import PageHeader from "../ui/PageHeader";
import usePageMeta from "../seo";

// An address the site doesn't have: say so, rather than landing on Discover.
export default function NotFound() {
  usePageMeta(() => ({ title: "Page not found", noindex: true }), [useLocation().pathname]);
  return (
    <div className="page">
      <PageHeader title="Page not found" />
      <p className="ui-note">There's nothing at this address. The link may be old, or missing a letter.</p>
      <Link className="btn btn-primary" to="/">Go to Discover</Link>
    </div>
  );
}
