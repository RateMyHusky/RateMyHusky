import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { fetchDepartmentDetail, type DepartmentDetail } from '../api/api';
import LoadError from '../components/LoadError';
import NotFound from './NotFound';
import ProfessorCatalog from './ProfessorCatalog';
import './Course.css';

/** /departments/:slug: the professor catalog with the department picked, under its own URL and title. */
export default function Department() {
  const { slug = '' } = useParams<{ slug: string }>();
  const [department, setDepartment] = useState<DepartmentDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<'not_found' | 'failed' | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    fetchDepartmentDetail(slug).then(res => {
      if (cancelled) return;
      if (res.ok) setDepartment(res.data);
      else {
        setDepartment(null);
        setLoadError(res.status === 404 ? 'not_found' : 'failed');
      }
      setLoading(false);
    });
    return () => { cancelled = true; };
  }, [slug]);

  if (loading) {
    return (
      <div className="course-page">
        <div className="course-shell">
          <div className="course-loading">Loading department data...</div>
        </div>
      </div>
    );
  }

  if (loadError === 'not_found') return <NotFound kind="department" />;
  if (loadError || !department) return <div className="course-page"><LoadError /></div>;

  return <ProfessorCatalog department={department} />;
}
