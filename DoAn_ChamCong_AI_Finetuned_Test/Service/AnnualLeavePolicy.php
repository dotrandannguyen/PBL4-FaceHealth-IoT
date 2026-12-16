<?php
declare(strict_types=1);

final class AnnualLeavePolicy {
    private static function parseDate(string $value): DateTimeImmutable {
        $date=DateTimeImmutable::createFromFormat('!Y-m-d',$value,new DateTimeZone('Asia/Ho_Chi_Minh'));
        if (!$date || $date->format('Y-m-d')!==$value || (int)$date->format('Y')<1900 || (int)$date->format('Y')>2099) {
            throw new DomainException('Ngày bắt đầu làm việc hoặc ngày tính không hợp lệ.');
        }
        return $date;
    }

    public static function calculate(string $hiredOn, int $baseDays, int $eligibleMonths, string $asOf): array {
        $hire=self::parseDate($hiredOn);
        $end=self::parseDate($asOf);
        if ($hire>$end) throw new DomainException('Ngày vào làm không thể sau ngày tính phép.');
        if (!in_array($baseDays,[12,14,16],true)) throw new DomainException('Mức phép cơ bản phải là 12, 14 hoặc 16 ngày.');
        $year=(int)$end->format('Y');
        $firstMonth=(int)$hire->format('Y')===$year?(int)$hire->format('m'):1;
        $possibleMonths=(int)$end->format('m')-$firstMonth+1;
        if ($eligibleMonths<0 || $eligibleMonths>$possibleMonths) {
            throw new DomainException('Số tháng đủ điều kiện vượt quá thời gian làm việc trong năm tính đến ngày đã chọn.');
        }
        $years=$year-(int)$hire->format('Y');
        $anniversary=$hire->setDate($year,(int)$hire->format('m'),(int)$hire->format('d'));
        // PHP normalizes Feb 29 to March 1 in a non-leap year.
        if ($end<$anniversary) $years--;
        $seniorityDays=intdiv($years,5);
        $twelfths=($baseDays+$seniorityDays)*$eligibleMonths;
        return [
            'hired_on'=>$hiredOn,'base_days'=>$baseDays,'eligible_months'=>$eligibleMonths,'as_of'=>$asOf,
            'seniority_years'=>$years,'seniority_days'=>$seniorityDays,'quota_twelfths'=>$twelfths,'quota'=>$twelfths/12,
        ];
    }
}
