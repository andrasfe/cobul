       IDENTIFICATION DIVISION.
       PROGRAM-ID. TYPES.
      * One data item of each kind, for the variable tests (T4, T5).
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  T-NUM-U          PIC 9(4).
       01  T-NUM-S          PIC S9(5)V99.
       01  T-NUM-SL         PIC S9(3) SIGN IS LEADING SEPARATE.
       01  T-NUM-ST         PIC S9(3) SIGN IS TRAILING SEPARATE.
       01  T-NUM-P          PIC 9(3)V9(3).
       01  T-COMP           PIC S9(4) COMP.
       01  T-COMP-U         PIC 9(9) COMP.
       01  T-COMP-18        PIC S9(18) COMP.
       01  T-COMP-V         PIC S9(5)V99 COMP.
       01  T-COMP3          PIC S9(7)V99 COMP-3.
       01  T-COMP3-U        PIC 9(5) COMP-3.
       01  T-COMP5          PIC S9(9) COMP-5.
       01  T-FLOAT          COMP-1.
       01  T-DOUBLE         COMP-2.
       01  T-ALPHA          PIC A(6).
       01  T-ALNUM          PIC X(10).
       01  T-ALNUM-J        PIC X(6) JUSTIFIED RIGHT.
       01  T-EDIT-Z         PIC ZZ,ZZ9.99.
       01  T-EDIT-S         PIC -9(3).99.
       01  T-EDIT-X         PIC XX/XX/XX.
       01  T-GROUP.
           05  T-G-A        PIC X(3).
           05  T-G-N        PIC 9(3).
           05  FILLER       PIC X(2).
       01  T-REDEF REDEFINES T-GROUP.
           05  T-R-ALL      PIC X(8).
       01  T-TABLE.
           05  T-ROW OCCURS 3 TIMES.
               10  T-CELL   PIC 9(2) OCCURS 4 TIMES.
               10  T-TAG    PIC X.
       01  T-ODO-N          PIC 9 VALUE 2.
       01  T-ODO.
           05  T-ODO-ITEM   PIC X(2) OCCURS 1 TO 5 TIMES
                            DEPENDING ON T-ODO-N.
       01  T-FLAG           PIC X VALUE 'N'.
           88  T-FLAG-YES   VALUE 'Y'.
           88  T-FLAG-NO    VALUE 'N'.
           88  T-FLAG-BLANK VALUE SPACE.
       01  T-CODE           PIC 9(2) VALUE 0.
           88  T-CODE-LOW   VALUE 1 THRU 9.
           88  T-CODE-TEN   VALUE 10.
           88  T-CODE-ZERO  VALUE ZERO.
       01  T-HIGH           PIC X(3).
           88  T-HIGH-HV    VALUE HIGH-VALUES.
           88  T-HIGH-LV    VALUE LOW-VALUES.
           88  T-HIGH-ALL   VALUE ALL 'AB'.
       01  T-SAME.
           05  T-DUP        PIC X(2) VALUE 'D1'.
           05  T-INNER.
               10  T-DUP    PIC X(2) VALUE 'D2'.
       PROCEDURE DIVISION.
       MAIN-PARA.
           PERFORM SHOW-PARA
           IF T-FLAG-YES
               DISPLAY 'FLAG IS YES'
           END-IF
           GOBACK.
       SHOW-PARA.
           DISPLAY 'NUM-U=' T-NUM-U ' NUM-S=' T-NUM-S
           DISPLAY 'ALNUM=' T-ALNUM ' CODE=' T-CODE
           DISPLAY 'CELL(2,3)=' T-CELL (2, 3).
