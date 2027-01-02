// The backend's own HTML, so this is what buyers get. An empty sandbox runs no scripts
// and keeps the email's styles and links away from the page.
export default function EmailPreview({
    html,
    title,
    className = "",
}: {
    html: string;
    title: string;
    className?: string;
}) {
    return <iframe sandbox="" srcDoc={html} title={title} className={`w-full bg-white ${className}`} />;
}
