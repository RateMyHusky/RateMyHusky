import { useEffect, useRef } from 'react';
import { Link, useLocation } from 'react-router-dom';
import Footer from '../components/Footer';
import Seo from '../components/Seo';
import { BANNER_SINCE, RATE_ENABLED } from '../config';
import './Terms.css';
import './Faq.css';

/* Answers describe how things work, never current totals: a count or percentage
   here would go stale on the next weekly refresh. No FAQPage JSON-LD, same as
   the crawler FAQ in backend/render.py (Google restricted that rich result). */

const SLIDE_MS = 800;

const Faq = () => {
  const { hash, key } = useLocation();
  const slideFrame = useRef(0);

  // Professor pages link to /faq#professors. React Router doesn't scroll to a
  // hash, and this runs after App's ScrollToTop, so the jump isn't undone. Keyed
  // on the location too: the sign-in modal can link to the hash already in the URL.
  useEffect(() => {
    if (!hash) return;
    document.getElementById(hash.slice(1))?.scrollIntoView();
  }, [hash, key]);

  // The student scrolling or leaving the page stops a slide instead of fighting it.
  useEffect(() => {
    const stop = () => cancelAnimationFrame(slideFrame.current);
    const events = ['wheel', 'touchstart', 'keydown'] as const;
    events.forEach(ev => window.addEventListener(ev, stop, { passive: true }));
    return () => {
      stop();
      events.forEach(ev => window.removeEventListener(ev, stop));
    };
  }, []);

  // The jump links slide instead of jumping: ease-in-out, so slow, fast, then slow.
  // Reduced-motion users get the plain jump. replaceState keeps the hash in the URL
  // without re-running the effect above, which would cut the slide short. Focus
  // moves to the section like a native jump, so the next Tab continues inside it.
  const slideTo = (e: React.MouseEvent<HTMLAnchorElement>, id: string) => {
    const el = document.getElementById(id);
    if (!el || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    cancelAnimationFrame(slideFrame.current);
    window.history.replaceState(window.history.state, '', `#${id}`);
    el.focus({ preventScroll: true });
    const start = window.scrollY;
    const distance = el.getBoundingClientRect().top - (parseFloat(getComputedStyle(el).scrollMarginTop) || 0);
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      window.scrollTo(0, start + distance);
      return;
    }
    const t0 = performance.now();
    let prev = start;
    let last = start;
    const step = (now: number) => {
      // Something else moved the page (scrollbar drag, autoscroll): let it win. iOS Safari
      // can report the position from a frame behind, so anywhere between the last two
      // positions this slide asked for still counts as the slide's own.
      const y = window.scrollY;
      if (y < Math.min(prev, last) - 1 || y > Math.max(prev, last) + 1) return;
      const t = Math.min((now - t0) / SLIDE_MS, 1);
      const eased = t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2;
      prev = last;
      last = start + distance * eased;
      window.scrollTo(0, last);
      if (t < 1) slideFrame.current = requestAnimationFrame(step);
    };
    slideFrame.current = requestAnimationFrame(step);
  };

  return (
    <div className="terms-page">
      <Seo
        title="FAQ — How RateMyHusky Works | RateMyHusky"
        description="Where RateMyHusky's Northeastern professor ratings come from, how rankings work, and how professors can correct or remove their information."
        canonical="https://ratemyhusky.com/faq"
      />
      <main className="terms-main">
        <div className="terms-shell">
          <header className="terms-header">
            <h1>Frequently Asked Questions</h1>
            <ul className="terms-meta faq-jump">
              <li><a href="#students" onClick={e => slideTo(e, 'students')}>For students</a></li>
              <li><a href="#professors" onClick={e => slideTo(e, 'professors')}>For professors</a></li>
            </ul>
          </header>

          <div className="terms-body">
            <section id="students" className="terms-section faq-group" tabIndex={-1}>
              <h2>For students</h2>

              <details><summary>Where do the ratings and reviews come from?</summary>
              <p>
                Ratings and written reviews come from RateMyProfessors
                {RATE_ENABLED ? ', and ratings also come from students through our own rating form' : ''}.
                The Reddit tab on a
                professor's page shows public posts and comments from Northeastern subreddits
                that mention that professor, with a link back to each original. We refresh the
                data every week.
              </p>
              </details>

              <details><summary>Is RateMyHusky run by Northeastern?</summary>
              <p>
                No. RateMyHusky is an independent student project. It is not affiliated with,
                endorsed by, or officially connected to Northeastern University or
                RateMyProfessors.
              </p>
              </details>

              <details id="google-account"><summary>How do I sign in with my husky.neu.edu account?</summary>
              <p>
                Every Northeastern student has a Google account at husky.neu.edu. It's separate
                from your Outlook email. If you haven't used it before, open it through Student Hub:
              </p>
              <ol>
                <li>
                  Go to{' '}
                  <a href="https://student.me.northeastern.edu/" target="_blank" rel="noopener noreferrer">
                    Student Hub
                  </a>
                </li>
                <li>Scroll down to <strong>My Documents</strong></li>
                <li>Click <strong>Google Drive</strong></li>
              </ol>
              <p>Then come back and sign in with that account.</p>
              </details>

              {RATE_ENABLED && (<>
              <details><summary>Can I write a review here?</summary>
              <p>
                Yes. Use the <Link to="/rate">rating form</Link> to rate a professor and course you
                took: you answer a few questions, add an optional comment, and you sign in with your husky.neu.edu account first. Once accepted, your rating shows up here after the next weekly refresh; a rating
                that is held, or that names a new professor or course, needs our review first.
                Comments show once they pass a quick check or our team reads them; an edited
                comment waits for our team.
                You can still post a review on RateMyProfessors too, and
                it will show up here after the refresh.
              </p>
              </details>

              </>)}

              <details><summary>How are the GOATED Professors ranked?</summary>
              <p>
                By rating and by how many students rated them. A very high score from only a
                few students counts for less than a slightly lower score from hundreds, so the
                list doesn't always go from highest rating to lowest. The ranking compares
                every professor on the same scale and doesn't adjust for how hard their
                department is.
              </p>
              </details>

              <details><summary>What does the sentiment bar on a Reddit comment mean?</summary>
              <p>
                It's an automated read of whether that comment speaks about the professor
                positively, negatively, or neutrally. It is generated by a model, not written by
                a person, and it scores each comment on its own, so sarcasm or a comment
                about several professors can be misread. Read the comment itself before you
                rely on the label.
              </p>
              </details>

              <details><summary>Why doesn't a professor have a photo?</summary>
              <p>
                We only use photos that Northeastern publishes on its own faculty and college
                directory pages. Many instructors, especially part-time and former faculty,
                don't have one there, so we don't either.
              </p>
              </details>

              <details><summary>Why does a professor have a page but no ratings?</summary>
              <p>
                Most instructors on Northeastern's course schedule since {BANNER_SINCE} get a
                page even when nobody has rated them on RateMyProfessors{RATE_ENABLED ? ' or here' : ''}. Their page
                shows the courses and terms they taught, and ratings appear after students
                submit them and the next weekly refresh runs.
              </p>
              </details>

              <details><summary>Why is a course missing from a professor's page?</summary>
              <p>
                A professor's course list combines the courses students have rated them in with
                the courses Northeastern's schedule shows them teaching since {BANNER_SINCE}. A
                course they taught before then that nobody has reviewed won't appear.
              </p>
              </details>

              <details><summary>Where do &ldquo;Last Taught&rdquo; and &ldquo;When it's offered&rdquo; come from?</summary>
              <p>
                From Northeastern's public course schedule, going back to {BANNER_SINCE}. They show
                when a course ran and who taught it, to read alongside the reviews. For seats,
                meeting times, and registration, use Northeastern's registration system or
                SearchNEU.
              </p>
              </details>

              <details><summary>How does Compare pick the best professor?</summary>
              <p>
                It starts with the rating, where more ratings count for more. If the leader is only
                slightly ahead and someone else clearly wins on hours, difficulty or how many students
                would take them again, it doesn't pick anyone and tells you the trade-off instead. Anyone
                with fewer than 10 ratings is shown but never recommended. If you started from a class, it
                uses the scores for that class.
              </p>
              </details>

              <details><summary>Where do the teaching award badges come from?</summary>
              <p>
                From the award lists Northeastern publishes, including the University
                Excellence in Teaching Award and college awards such as Khoury's. Each badge
                links to the announcement it came from.
              </p>
              </details>

              <details><summary>Something on the site is wrong. How do I report it?</summary>
              <p>
                Use &ldquo;Feedback&rdquo; at the bottom of any page and
                choose &ldquo;Wrong or Missing
                Data.&rdquo; A link to the page in question helps.
              </p>
              </details>

              </section>

            <section id="professors" className="terms-section terms-section--last faq-group" tabIndex={-1}>
              <h2>For professors</h2>

              <details><summary>What does RateMyHusky publish about me?</summary>
              <p>
                Your name, department, and college; the courses and terms you taught and their
                average class sizes, from Northeastern's public course schedule; your ratings and
                reviews from RateMyProfessors{RATE_ENABLED ? ', and ratings from our rating form' : ''}; public Reddit
                comments that mention you; any teaching awards
                Northeastern has announced; and a photo if Northeastern publishes one on its
                directory pages. We publish no contact details and nothing that isn't already
                public in those sources. The full list is in{' '}
                the professors section of our <Link to="/privacy">Privacy Policy</Link>.
              </p>
              </details>

              <details><summary>Why do I have a page if I'm not on RateMyProfessors?</summary>
              <p>
                Pages are built from Northeastern's public course schedule as well as from
                RateMyProfessors, so most instructors who taught a course since {BANNER_SINCE} have
                one, listing the courses and terms they taught. You can have it corrected or removed the
                same way as any other page.
              </p>
              </details>

              <details><summary>How do you know a request is really from me?</summary>
              <p>
                By your email. Whenever you contact us as a professor, include your
                Northeastern email address. On the feedback form (&ldquo;Feedback&rdquo; at the bottom of any page),
                choose &ldquo;Data Deletion&rdquo;; it requires an email. Without one we have no way to tell your request apart from someone else using
                your name, and no way to reply to you. We confirm the request with you at that
                address before we change or remove anything.
              </p>
              </details>

              <details><summary>Can I have my page removed?</summary>
              <p>
                Yes, including if you no longer teach at Northeastern. Email{' '}
                <a href="mailto:legal@ratemyhusky.com">legal@ratemyhusky.com</a> from your
                Northeastern address, or use the feedback form, choose
                &ldquo;Data Deletion&rdquo;, and enter your Northeastern email. We honor these requests once
                we've confirmed them with you. Your name goes on a removal list that every
                weekly refresh checks, so your page won't come back. We can't remove your data
                from RateMyProfessors or Reddit themselves.
              </p>
              </details>

              <details><summary>Something on my page is wrong. Will you fix it?</summary>
              <p>
                Yes. If your photo, department, college, course list, or awards are wrong or
                missing, use the feedback form, choose &ldquo;Data Deletion&rdquo;,
                and enter your Northeastern email; or email{' '}
                <a href="mailto:support@ratemyhusky.com">support@ratemyhusky.com</a> from that
                address. For a missing teaching award, include a link to Northeastern's
                announcement of it.
              </p>
              </details>

              <details><summary>My page mixes me up with someone else who has the same name.</summary>
              <p>
                Reviews and Reddit comments are matched to professors by name, so two people
                who share a name can end up on one page. Report it the same way, with your
                Northeastern email, and tell us which reviews or comments aren't about you.
                We'll separate the pages or remove what isn't yours.
              </p>
              </details>

              <details><summary>Can I get a review taken down?</summary>
              <p>
                Reviews come from RateMyProfessors, so a review you believe breaks their rules
                has to be flagged there. Once RateMyProfessors removes it, it disappears from
                RateMyHusky at the next weekly refresh.
              </p>
              </details>

              <details><summary>A Reddit comment on my page is about someone else, or its sentiment label is wrong.</summary>
              <p>
                Tell us through the feedback form (&ldquo;Data Deletion&rdquo;) with your
                Northeastern email, a link to your page, and the comment. Reddit comments are
                matched to professors by name, and a comment about someone else is removed from your page. A sentiment label
                that clearly misreads the comment is corrected.
              </p>
              </details>

              <details><summary>Can I respond to reviews?</summary>
              <p>
                No. RateMyHusky doesn't host responses to reviews, from professors or anyone
                else.
              </p>
              </details>

              </section>
          </div>
        </div>
      </main>
      <Footer />
    </div>
  );
};

export default Faq;
