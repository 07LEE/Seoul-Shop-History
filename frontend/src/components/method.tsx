import { useEffect, type ReactNode } from 'react'
import { X } from 'lucide-react'

import type { AppConfig } from '@/lib/api'
import { num } from '@/lib/format'

/** One line naming the data and its date, with the way into the "how we counted" panel. */
export function SourceLine({ data, onMethod, className = '' }: { data: AppConfig['data']; onMethod: () => void; className?: string }) {
  return (
    <p className={`text-muted-foreground text-[11.5px] ${className}`}>
      서울시 인허가 데이터 · {data.fetched_on} 수집{' · '}
      <button className="cursor-pointer underline underline-offset-2" onClick={onMethod}>어떻게 셌나</button>
    </p>
  )
}

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-4">
      <h3 className="text-[14px] font-semibold">{title}</h3>
      <div className="mt-1 space-y-1.5 text-[13px] leading-relaxed text-[#55524c]">{children}</div>
    </section>
  )
}

/** How the figures were counted, from the same settings the server counts with. */
export function MethodPanel({ config, onClose }: { config: AppConfig; onClose: () => void }) {
  const { data: d, method: m, survival: s } = config
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="fixed inset-0 z-30 grid place-items-center bg-black/20 p-3" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label="어떻게 셌나"
        className="glass relative max-h-[85dvh] w-full max-w-[560px] overflow-y-auto px-5 py-5 sm:px-7 sm:py-6" onClick={(e) => e.stopPropagation()}>
        <button aria-label="닫기" onClick={onClose} className="text-muted-foreground absolute top-2 right-2 grid size-9 cursor-pointer place-items-center">
          <X className="size-4" />
        </button>
        <h2 className="text-lg font-semibold">어떻게 셌나</h2>

        <Part title="데이터">
          <p>
            서울시 열린데이터광장의 음식점 인허가 정보다. {d.fetched_on}에 받았고, 가장 최근 기록은 {d.last_record}이다.
            인허가 {num(d.licenses)}건을 가게 {num(d.businesses)}곳으로 묶었다. {m.collect_every_days}일마다 새로 받아 다시 센다.
          </p>
          <p>위치가 없는 가게 {num(d.unlocated)}곳은 숫자에는 들어가지만 지도에는 나오지 않는다.</p>
        </Part>

        <Part title="가게 하나를 세는 법">
          <p>
            같은 번지에서 같은 업태가 폐업 뒤 {m.succession_max_gap_days}일 안에 다시 인허가를 받았고 면적이나 상호가 같으면,
            주인만 바뀐 것으로 보고 한 가게로 센다.
          </p>
          <p>폐업일은 실제로 문 닫은 날이 아니라 폐업이 처리된 날이다.</p>
        </Part>

        <Part title={`${s.years}년 생존율`}>
          <p>
            어느 해에 문 연 가게 중 {s.years}년 뒤에도 영업 중인 비율이다. {s.years}년을 다 지켜본 해까지만 센다.
            동네별 생존율은 최근 {s.window_years}년 동안 문 연 가게로 계산했다.
          </p>
          <p>
            {m.survival_min_days}일 안에 닫은 임시 영업과, 같은 구에서 하루에 {num(m.bulk_close_min)}곳 넘게 폐업 처리된 구청의 일괄 정리는 뺐다.
          </p>
          <p>
            가게가 적은 동네는 우연히 높거나 낮게 나오기 쉬워서 서울 평균 쪽으로 당겨 계산했다. 문 연 가게가 {s.min_opened}곳이 안 되는 동네는 빼고,{' '}
            {s.few_below}곳이 안 되는 업종은 흐리게 표시한다.
          </p>
          <p>
            신고 없이 문 닫은 가게는 몇 년 뒤 구청이 정리하므로, 최근에 문 연 가게의 생존율은 실제보다 조금(2~3%p쯤) 높게 나온다.
          </p>
        </Part>

        <Part title="업종">
          <p>
            인허가의 업태 이름을 한식, 카페 같은 묶음으로 나눴다. 업태가 '기타'인 가게는 상호에 든 낱말(커피, 치킨 등)로 한 번 더 나눴다.
          </p>
          <p>
            새 가게일수록 업태를 '기타'로 신고하는 일이 많고, 상호로도 나누지 못한 가게가 남아 있다. 그래서 업종별 최근 흐름은 방향만 참고하는 것이 좋다.
          </p>
        </Part>

        <Part title="공식 통계와 맞춰 보기">
          <p>
            2021~2025년을 서울시 상권분석서비스의 외식업 점포 수와 비교했다. 서울 전체 점포 수는 3% 안쪽으로 같았고,
            해마다 늘고 준 방향도 같았다(2024년부터 감소). 업종별로는 카페, 양식, 분식처럼 방향이 다른 업종이 있었다.
          </p>
        </Part>
      </div>
    </div>
  )
}
