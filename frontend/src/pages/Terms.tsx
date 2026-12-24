import Footer from '../components/Footer';
import { ASK_ENABLED, RATE_ENABLED } from '../config';
import './Terms.css';

// Section 9 (ratings) is hidden while the rating form is off, and the Ask section after it while
// Ask is off. Later sections shift by this much (negative when both are shown).
const askSection = RATE_ENABLED ? 10 : 9;
const n = (RATE_ENABLED ? 0 : 1) - (ASK_ENABLED ? 1 : 0);

const Terms = () => {
  return (
    <div className="terms-page">
      <main className="terms-main">
        <div className="terms-shell">
          <header className="terms-header">
            <h1>Terms &amp; Conditions</h1>
            <p className="terms-meta">Effective December 21, 2026</p>
          </header>

          <div className="terms-body">
            <section className="terms-section">
              <h2>1. About the Service</h2>
              <p>
                By accessing or using RateMyHusky, you agree to be bound by these Terms and
                our{' '}
                <a href="/privacy">Privacy Policy</a>. If you do not agree, do not use the
                service.
              </p>
              <p>
                RateMyHusky is an aggregator of professor and course information for
                Northeastern University students. Data displayed on this platform is sourced from
                RateMyProfessors, from Northeastern's public course catalog, course schedule
                (NUBanner), faculty directory pages, and teaching award announcements, and from
                publicly available discussion
                on Reddit{RATE_ENABLED ? ', and it also includes ratings that students submit through the rating form on this site' : ''}.
                Alongside that source data we show figures we compute from it, such as averages,
                blended ratings, department comparisons, and sentiment labels derived from Reddit text.
                Those are our estimates, not numbers published by any source.
                {ASK_ENABLED ? ' Ask, the question feature, writes answers automatically from the same data (see Section ' + askSection + ').' : ''}
              </p>
              <p>
                RateMyHusky is an independent student project and is not affiliated with,
                endorsed by, or officially connected to Northeastern University or RateMyProfessors.
                "Husky" in "RateMyHusky" refers to the dog breed and is not intended to imply
                any association with Northeastern University's trademarks or branding.
              </p>
            </section>

            <section className="terms-section">
              <h2>2. Eligibility &amp; Access</h2>
              <p>
                Most content on RateMyHusky is publicly accessible without an account. However,
                {ASK_ENABLED ? ' bookmarks, rating a professor and asking Ask about professors and courses require' : ' access to the bookmarks feature and to rating a professor requires'} signing in
                with a valid Northeastern University Google account (<code>@husky.neu.edu</code>).
              </p>
              <p>
                By signing in, you confirm that you are at least 18 years of age and that you
                are authorized to use the Google account you provide. Access may be revoked at
                any time if the service is misused.
              </p>
            </section>

            <section className="terms-section">
              <h2>3. Authentication &amp; Account Data</h2>
              <p>
                Sign-in is handled through Google OAuth 2.0, restricted to <code>@husky.neu.edu</code> accounts.
                When you authenticate, Google provides your name, email address, profile photo,
                and account id to RateMyHusky.
              </p>
              <p>
                This information is kept in a sign-in token that is stored in your
                browser. The token expires after 7 days.
                The per-user data we store server-side is your bookmarks{RATE_ENABLED ? ', your pseudonymous ratings' : ''}{ASK_ENABLED ? ', your Ask questions' : ''} and, if you fill out the course picks questions, your course picks profile and browsing activity, described
                below and in our <a href="/privacy">Privacy Policy</a>. Signing out deletes the
                token from your browser.
              </p>
              <p>
                Bookmarks are stored server-side. If you bookmark a professor or course, we store that
                bookmark server-side, tied to your Google account id; it persists across
                sign-ins until you remove it or request deletion (see Section 4, "Data We
                Collect," and our <a href="/privacy">Privacy Policy</a> for what is stored, how
                long it is kept, and how to request deletion).
              </p>
            </section>

            <section className="terms-section">
              <h2>4. Data We Collect</h2>
              <p>When you use RateMyHusky, the following data may be collected or stored:</p>
              <ul>
                <li>
                  <strong>From Google sign-in:</strong> your name, email address
                  (<code>@husky.neu.edu</code>), and profile photo, stored only in your
                  browser's sign-in token.
                </li>
                <li>
                  <strong>Browser preferences and state:</strong> your theme (dark/light),
                  catalog view mode, and dismissed on-page tips are saved in your browser
                  {RATE_ENABLED ? ', along with when you last saw or skipped a prompt to rate a professor, how often you skipped one, which professors you rated from this browser and when, and the last day you visited' : ''}.
                  While you sign in, your browser also holds a short-lived marker that sign-in is
                  underway and any bookmark you clicked before signing in, until sign-in
                  finishes or you close the tab; that bookmark is then saved to your account.
                  {ASK_ENABLED ? ' Ask keeps your recent conversation there until you close the tab or sign out.' : ''}
                  {' '}Otherwise this data stays on your device and is never synced to our
                  servers{RATE_ENABLED ? ', except for the rating form\'s device ID, which is kept there too and sent to us when you use the rating form (see Ratings below)' : ''}.
                </li>
                <li>
                  <strong>Usage data:</strong> Vercel Speed Insights collects anonymous
                  performance metrics, such as how fast pages load. Google Analytics collects
                  page views, including each page's address (which contains any catalog search
                  you type), using a cookie with a random identifier, so its data is
                  pseudonymous rather than anonymous. We do not send it your name, email, or
                  account id.
                </li>
                {RATE_ENABLED && (
                <li>
                  <strong>Ratings:</strong> when you submit a rating, we store your answers and
                  an optional comment, with a coded version of your Google account id, coded versions
                  of a random device ID and of your IP address and network, the network type, and
                  the time the form took. This data
                  is pseudonymous, not anonymous. See our <a href="/privacy">Privacy Policy</a>{' '}
                  for what is kept, for how long, and how to request deletion.
                </li>
                )}
                <li>
                  <strong>Bookmarks:</strong> when you bookmark a professor or course while
                  signed in, we store your Google account id, the item type (professor or
                  course), the professor or course identifier, and a timestamp, server-side in
                  our database. See our{' '}
                  <a href="/privacy">Privacy Policy</a> for details on retention and deletion.
                </li>
                {ASK_ENABLED && (
                <li>
                  <strong>Ask questions:</strong> we store each question Ask checks with its AI
                  model with the answer it got and how it was handled. Only signed-in accounts can
                  send those questions, and for 30 days they are stored with your Google account id,
                  so they are not anonymous; after that the account id is removed, what Ask sent to
                  its AI model is removed after 180 days, and the rest is kept. A question blocked as an attempt to manipulate
                  Ask is recorded without its text. Questions about how the site works that Ask
                  recognizes by their wording are not stored. We do not store your IP address
                  with them. See our{' '}
                  <a href="/privacy">Privacy Policy</a> for details.
                </li>
                )}
              </ul>
              <p>
                We do <strong>not</strong> log or store your search queries, which professor or
                course pages you viewed, or any other browsing activity ourselves, except as described under Course picks profile and browsing activity in our Privacy Policy, though our
                hosting providers' request logs record the address of each request, which
                includes any search.{ASK_ENABLED ? ' Questions you send to Ask are different: we store them as described above.' : ''} Your IP
                address is used in the moment to limit abuse. We never store it in raw
                form{RATE_ENABLED ? '; only if you submit a rating do we store coded versions of it' : ''}.
              </p>
            </section>

            <section className="terms-section">
              <h2>5. Feedback Form</h2>
              <p>
                RateMyHusky includes a feedback form that accepts a message type, description,
                and an email address. Submissions from this form are transmitted to
                the RateMyHusky team via email and are not stored in our database. Submitted
                information is used solely to improve the service and will not be shared with
                third parties. The email address is optional for most message types but is
                required for an "Account Deletion" request, which also requires you to be signed in
                so your account identifier can be included and we can act on the correct account. It is
                also required for a professor's request to correct or remove their page, so we
                can confirm the request with them.
              </p>
            </section>

            <section className="terms-section">
              <h2>6. Third-Party Services</h2>
              <p>RateMyHusky integrates with the following third-party services:</p>
              <ul>
                <li>
                  <strong>Google OAuth 2.0</strong>: handles authentication. Your use of
                  Google sign-in is subject to Google's Terms of Service and Privacy Policy.
                </li>
                <li>
                  <strong>Resend</strong>: delivers feedback-form email to our team.
                </li>
                <li>
                  <strong>Cloudflare Turnstile</strong>: a CAPTCHA that protects the feedback
                  form{RATE_ENABLED ? ' and the rating form' : ''} from automated abuse.
                </li>
                {(ASK_ENABLED || RATE_ENABLED) && (
                <li>
                  <strong>Groq</strong>:{ASK_ENABLED ? ' checks Ask questions and writes Ask answers from the reviews we send with each question' : ''}{ASK_ENABLED && RATE_ENABLED ? '; it also' : ''}{RATE_ENABLED ? ' checks the text of rating comments for abuse and runs an automated reviewer that checks ratings held for review' : ''}.
                </li>
                )}
                {RATE_ENABLED && (<>
                <li>
                  <strong>OpenAI Moderation</strong>: checks the text of rating comments for
                  abuse when the Groq check is not set up.
                </li>
                </>)}
                <li>
                  <strong>Vercel Speed Insights</strong>: collects anonymous performance
                  data to help improve the service.
                </li>
                <li>
                  <strong>Google Analytics</strong>: collects pseudonymous usage data such as
                  page views and engagement to help us understand how the service is used. It
                  uses cookies; we do not send it your name, email, or account id. Subject to{' '}
                  <a
                    href="https://policies.google.com/privacy"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    Google's Privacy Policy
                  </a>.
                </li>
                <li>
                  <strong>Google AdSense</strong>: Google's advertising service, which may use
                  cookies to show and measure ads. Subject to{' '}
                  <a
                    href="https://policies.google.com/privacy"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    Google's Privacy Policy
                  </a>.
                </li>
                <li>
                  <strong>Vercel, Railway &amp; Oracle Cloud Infrastructure</strong>: host the site, the API,
                  and the database. Availability of RateMyHusky depends on these providers.
                </li>
                <li>
                  <strong>RateMyProfessors</strong>: professor ratings and review data are
                  sourced from RateMyProfessors. This data remains subject to RateMyProfessors'
                  own terms and usage policies.
                </li>
                <li>
                  <strong>Northeastern faculty directory pages</strong>: professor photos are
                  sourced from the public college and department directory pages that publish them.
                </li>
                <li>
                  <strong>Northeastern teaching award announcements</strong>: teaching awards
                  shown on professor pages are sourced from the award pages and news posts
                  Northeastern publishes, and each links to its announcement.
                </li>
                <li>
                  <strong>Northeastern course schedule (NUBanner)</strong>: the courses and
                  terms each professor taught, and class sizes, are sourced from Northeastern's
                  public course schedule.
                </li>
                <li>
                  <strong>Northeastern course catalog</strong>: course names, departments,
                  descriptions, credits, prerequisites, corequisites, and NUPath attributes are
                  sourced from the public course catalog at catalog.northeastern.edu.
                </li>
                <li>
                  <strong>Reddit</strong>: publicly available discussion mentioning professors is
                  sourced from Reddit and remains subject to Reddit's own terms and policies.
                </li>
              </ul>
            </section>

            <section className="terms-section">
              <h2>7. Intellectual Property &amp; Data Sources</h2>
              <p>
                Review content and ratings sourced from RateMyProfessors remain subject to
                RateMyProfessors' intellectual property rights and terms of use. The faculty
                photos published on Northeastern University's directory pages, its teaching
                award announcements, and the course descriptions in its public course catalog
                remain its property, and we display
                them as they are published there. Reddit content
                remains the property of its authors and of Reddit.
              </p>
              <p>
                You may not scrape, bulk-download, reproduce, or redistribute the aggregated
                data presented on RateMyHusky for any commercial or systematic purpose.
              </p>
            </section>

            <section className="terms-section">
              <h2>8. Acceptable Use</h2>
              <p>By using RateMyHusky, you agree not to:</p>
              <ul>
                <li>Use automated scripts, bots, or crawlers to access the service (we limit abusive traffic)</li>
                <li>Attempt to access, steal, or forge other users' session tokens or credentials</li>
                <li>
                  Circumvent rate limits, access controls, the CAPTCHA on the
                  feedback{RATE_ENABLED ? ' and rating forms' : ' form'}, or a maintenance page
                </li>
                <li>
                  Use data from this platform, including review text and Reddit excerpts, to
                  harass, target, defame, or harm any individual professor or instructor
                </li>
                {ASK_ENABLED && (
                <li>
                  Try to make Ask ignore its instructions, reveal how it works internally, or
                  produce content that harasses, targets, or defames anyone
                </li>
                )}
                <li>Attempt to reverse-engineer, overload, or otherwise disrupt the service</li>
              </ul>
              <p>
                We limit abusive traffic across the site{ASK_ENABLED ? ', and how many questions each account can send to Ask' : ''}. Repeated misuse may result in
                suspension of your access, as described in Section {16 - n}.
              </p>
            </section>

            {RATE_ENABLED && (
            <section className="terms-section">
              <h2>9. Ratings You Submit</h2>
              <p>
                If you submit a rating, be honest and rate only classes you took. Comments must
                not contain threats, harassment, sexual comments, attacks on anyone's appearance,
                identity, or private life, anyone's personal contact details, spam, or claims
                you know to be false. We may use ratings in aggregate, hold or remove any rating,
                and keep one rating per professor and course per account. A rating submitted before
                sign-in was required isn't linked to any account, so rating the same class again
                while signed in adds a separate rating. See our{' '}
                <a href="/privacy">Privacy Policy</a> for what we store with a rating.
              </p>
              <p>
                By submitting a rating, you confirm that it is your own, and you give
                RateMyHusky a free, non-exclusive license to store, display, and use it on the
                service, including in the figures we compute from it, for as long as we keep it.
                You can ask us to delete your rating at any time, as our{' '}
                <a href="/privacy">Privacy Policy</a> describes.
              </p>
            </section>
            )}

            {ASK_ENABLED && (
            <section className="terms-section">
              <h2>{askSection}. Using Ask</h2>
              <p>
                Ask answers questions about professors, courses, and how the site works. Answers
                about professors and courses are written automatically by an AI model from
                ratings, reviews, and Reddit discussion. Such an answer summarizes what those
                sources say. It is not a statement of fact by RateMyHusky, and it can misread,
                misstate, or leave out what the sources say. Check the sources an answer cites
                before relying on it.
              </p>
              <p>
                Do not include your own or anyone else's personal information in a question.
                Questions Ask checks with its AI model are stored (with your account id for the
                first 30 days, without it after that), can be read by our team, and are sent to Groq to be checked and answered, as our{' '}
                <a href="/privacy">Privacy Policy</a> describes.
              </p>
              <p>
                Ask is limited to questions about Northeastern professors, courses, and this site.
                Questions outside that scope, or that try to misuse Ask, count against your
                account: repeated ones lower how many questions you can ask each day and can
                suspend your access to Ask. Only the last 7 days count. You can appeal a
                suspension through the feedback form. We may limit, change, or switch off Ask at
                any time.
              </p>
            </section>
            )}

            <section className="terms-section">
              <h2>{10 - n}. Availability &amp; Changes to the Service</h2>
              <p>
                RateMyHusky is a student-run project offered without any uptime commitment. We
                take the site down for maintenance, add and remove features, and switch features
                off when they need work. Source data is refreshed on a schedule, so figures shown
                on a page can change between visits, and a professor or course can appear, change,
                or disappear as the sources and our matching improve.
              </p>
            </section>

            <section className="terms-section">
              <h2>{11 - n}. Professor &amp; Instructor Removal Requests</h2>
              <p>
                If you are a professor or instructor and you want your information removed from
                RateMyHusky, email{' '}
                <a href="mailto:legal@ratemyhusky.com">legal@ratemyhusky.com</a> or use the
                feedback form (&ldquo;Data Deletion&rdquo;), and include
                your Northeastern email address. We confirm each
                request at that address before acting on it, so that no one can remove or change
                a professor's information by using their name; a request without a Northeastern
                email address cannot be verified or answered. We honor confirmed requests: your
                page, imported ratings and comments, and Reddit mentions are deleted,
                {RATE_ENABLED ? ' ratings submitted through our own rating form about you are deleted on request,' : ''} and your name is added to a removal list that every data
                loader checks, so a later refresh does not bring them back. We cannot remove your
                data from RateMyProfessors or Reddit themselves; please contact those sources
                directly. Our <a href="/privacy">Privacy Policy</a> describes what we publish and
                the limits of what removal covers.
              </p>
              <p>
                If information on your page is wrong or missing instead, request a correction the
                same way, with your Northeastern email address. We correct it after confirming the
                request with you.
              </p>
            </section>

            <section className="terms-section">
              <h2>{12 - n}. No Warranties &amp; Data Accuracy</h2>
              <p>
                Professor ratings and review comments are sourced from external
                systems{RATE_ENABLED ? ' and from students' : ''}, and may be
                incomplete, outdated, or inaccurate. Figures we compute (blended ratings,
                averages, and Reddit sentiment labels) depend
                on that source data and on matching a professor's name across systems that spell
                it differently, so they can be wrong even when the sources are right.{ASK_ENABLED ? ' Ask answers are generated automatically and can be wrong in the same ways, or misstate what their sources say.' : ''} RateMyHusky
                makes no guarantees about the accuracy, completeness, or timeliness of anything
                displayed on the platform.
              </p>
              <p>
                We encourage you to use RateMyHusky as one of several resources when making
                course registration decisions, not as the sole basis for those decisions. If you
                spot something wrong, report it through the feedback form under "Wrong or Missing Data."
              </p>
            </section>

            <section className="terms-section">
              <h2>{13 - n}. Limitation of Liability</h2>
              <p>
                RateMyHusky is provided "as-is" without warranties of any kind, express or
                implied. To the fullest extent permitted by law, RateMyHusky and its developers
                are not liable for any damages arising from your use of or inability to use
                the service, including decisions made based on data presented on this platform.
              </p>
            </section>

            <section className="terms-section">
              <h2>{14 - n}. Changes to These Terms</h2>
              <p>
                We may update these Terms from time to time. The effective date at the top of
                this page will be updated when changes are made. Continued use of RateMyHusky
                after changes are posted constitutes your acceptance of the revised Terms.
              </p>
            </section>

            <section className="terms-section">
              <h2>{15 - n}. Indemnification</h2>
              <p>
                You agree to defend, indemnify, and hold harmless RateMyHusky and its developers
                from and against any claims, damages, losses, or expenses (including reasonable
                legal fees) arising out of or related to your use of the service, your violation
                of these Terms, or your violation of any third-party rights.
              </p>
            </section>

            <section className="terms-section">
              <h2>{16 - n}. Termination</h2>
              <p>
                We reserve the right to suspend or terminate your access to RateMyHusky at any
                time, with or without notice, if we believe you have violated these Terms or are
                misusing the service. Upon termination, your right to use the service ceases
                immediately.
              </p>
            </section>

            <section className="terms-section">
              <h2>{17 - n}. DMCA &amp; Content Removal</h2>
              <p>
                RateMyHusky aggregates publicly available data from third-party sources. If you
                believe content displayed on this platform infringes your copyright or should be
                removed for another legal reason, please contact us at{' '}
                <a href="mailto:legal@ratemyhusky.com">legal@ratemyhusky.com</a> with a
                description of the content and the basis for your removal request. We will
                review and respond in good faith. Professors and instructors asking to be removed
                should see Section {11 - n}, which does not require a legal basis.
              </p>
            </section>

            <section className="terms-section">
              <h2>{18 - n}. Governing Law</h2>
              <p>
                These Terms are governed by the laws of the Commonwealth of Massachusetts,
                without regard to conflict of law principles. Any disputes arising from these
                Terms or your use of RateMyHusky shall be resolved exclusively in the state or
                federal courts located in Suffolk County, Massachusetts, and you consent to
                personal jurisdiction in those courts.
              </p>
            </section>

            <section className="terms-section">
              <h2>{19 - n}. Severability</h2>
              <p>
                If any provision of these Terms is found to be unenforceable or invalid under
                applicable law, that provision will be modified to the minimum extent necessary
                to make it enforceable, or severed if modification is not possible. The remaining
                provisions will continue in full force and effect.
              </p>
            </section>

            <section className="terms-section terms-section--last">
              <h2>{20 - n}. Contact</h2>
              <p>
                If you have questions about these Terms or want to report an issue, please email
                us at <a href="mailto:support@ratemyhusky.com">support@ratemyhusky.com</a>.
              </p>
            </section>
          </div>
        </div>
      </main>
      <Footer />
    </div>
  );
};

export default Terms;
