import Link from "next/link";
import { ArrowLeft } from "lucide-react";

export default function NotFound() {
  return (
    <div className="notfound-page">
      <span className="eyebrow">Relay · 404</span>
      <h1>
        This lane does not exist.
      </h1>
      <p>The page you asked for is not on the intake desk. Head back and pick a load.</p>
      <Link href="/" className="btn btn-primary">
        <ArrowLeft size={15} aria-hidden="true" />
        Back to the intake desk
      </Link>
    </div>
  );
}
