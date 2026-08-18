import React from 'react';

interface SkeletonProps {
  className?: string;
  width?: string | number;
  height?: string | number;
  borderRadius?: string | number;
  style?: React.CSSProperties;
}

export const Skeleton: React.FC<SkeletonProps> = ({
  className = '',
  width,
  height,
  borderRadius,
  style,
}) => {
  return (
    <div
      className={`skeleton-shimmer ${className}`}
      style={{
        width: width ?? '100%',
        height: height ?? '20px',
        borderRadius: borderRadius ?? '6px',
        ...style,
      }}
      aria-hidden="true"
    />
  );
};

export const SkeletonCard: React.FC<{ rows?: number }> = ({ rows = 4 }) => {
  return (
    <div
      style={{
        padding: '20px',
        borderRadius: '12px',
        border: '1px solid var(--border-color)',
        background: 'var(--bg-secondary)',
        display: 'flex',
        flexDirection: 'column',
        gap: '12px',
      }}
    >
      <Skeleton height="24px" width="60%" />
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} height="14px" width={i % 2 === 0 ? '90%' : '75%'} />
      ))}
    </div>
  );
};

export const SkeletonGraph: React.FC = () => {
  return (
    <div
      style={{
        height: '100%',
        minHeight: '400px',
        borderRadius: '12px',
        border: '1px solid var(--border-color)',
        background: 'var(--bg-secondary)',
        padding: '30px',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        gap: '24px',
      }}
    >
      <div style={{ display: 'flex', gap: '40px', alignItems: 'center' }}>
        <Skeleton width="120px" height="60px" borderRadius="10px" />
        <Skeleton width="80px" height="2px" />
        <Skeleton width="140px" height="60px" borderRadius="10px" />
      </div>
      <div style={{ display: 'flex', gap: '30px', alignItems: 'center' }}>
        <Skeleton width="100px" height="50px" borderRadius="10px" />
        <Skeleton width="120px" height="50px" borderRadius="10px" />
        <Skeleton width="110px" height="50px" borderRadius="10px" />
      </div>
    </div>
  );
};
