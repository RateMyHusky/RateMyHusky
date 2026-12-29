import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { fetchDepartmentDetail, type DepartmentDetail } from '../api/api';
import LoadError from '../components/LoadError';
import NotFound from './NotFound';
import ProfessorCatalog from './ProfessorCatalog';
import './Course.css';

/** /departments/:slug: the professor catalog with the department picked, under its own URL and title.
 *  Also renders /professors (no slug), so the open filters survive a move between the two. */
export default function Department() {
  const { slug } = useParams<{ slug: string }>();
  const [department, setDepartment] = useState<DepartmentDetail | null>(null);
  const [loadError, setLoadError] = useState<{ slug: string; status: number } | null>(null);
  const loaded = department?.slug === slug;

  useEffect(() => {
    if (!slug || loaded) return;
    let cancelled = false;
    fetchDepartmentDetail(slug).then(res => {
      if (cancelled) return;
      if (res.ok) setDepartment(res.data);
      else setLoadError({ slug, status: res.status });
    });
    return () => { cancelled = true; };
  }, [slug, loaded]);

  if (!slug) return <ProfessorCatalog />;
  if (department && loaded) return <ProfessorCatalog department={department} />;

  if (loadError?.slug !== slug) {
    return (
      <div className="course-page">
        <div className="course-shell">
          <div className="course-loading">Loading department data...</div>
        </div>
      </div>
    );
  }

  if (loadError.status === 404) return <NotFound kind="department" />;
  return <div className="course-page"><LoadError /></div>;
}
